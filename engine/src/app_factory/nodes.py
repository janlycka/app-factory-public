"""The graph's nodes (ADR-002 sections 2-6).

Every stage runs inside `run_stage`, the stage wrapper:

1. At entry it asks `caps.check_caps(...)` (through the module, so a switch-off plugin can
   patch it). A reason: a `capped` stage row and events, no work, route to `stopped` with
   the reason.
2. Else a stage row and a `stage_started` event, then the stage's work with a `CallSink`
   for this attempt, then a `stage_finished` event with the attempt's duration and cost.
3. `EngineError`: a `failed` row; route back to the same stage (a retry; the next entry's
   `check_caps` stops it when the retries are used up). `CapReachedError` (the budget
   check before a model call): a `capped` row, route to `stopped`. `MeterError` (a call
   that may have been paid was not booked): a `failed` row, never retried, route to
   `stopped` with reason `refused:meter`. Any other exception,
   `NotApprovedError` included, closes the row as `failed` and propagates: it is never
   retried, and the runner stops the run.

The stage work functions (`intake`, `shape`, `layouts`, `plan`, `build`, `checks`, `review`,
`learn`, `deliver`) take `(state, ctx, at)` and return `(update, goto)`; they can be called
directly (C8a calls `build`). The approval nodes call `interrupt(...)` first, with nothing
before it (Spike A trap 1); after the answer they record it and route.

Routing is by `Command(goto=...)` only; no stage has a static edge.
"""

import json
import re
import shutil
import subprocess
import threading
import time
import unicodedata
from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, cast

from langchain_core.language_models import BaseChatModel
from langchain_core.messages import BaseMessage, HumanMessage, SystemMessage
from langgraph.config import get_config
from langgraph.graph import END
from langgraph.types import Command, interrupt

from app_factory import (
    caps,
    config,
    criteria,
    flutter_target,
    guard,
    icons,
    models,
    outside,
    outside_builder,
    overview,
    prompts,
    readme,
    rulebook,
    stage_models,
    wireframe,
)
from app_factory.config import Settings
from app_factory.errors import (
    SERVER_TIMED_OUT,
    CapReachedError,
    EngineError,
    FlutterStopError,
    GuardStopError,
    MeterError,
    ModelProviderError,
    ModelTransientError,
    NotApprovedError,
    OutsideStopError,
    ReviewFallbackCappedError,
    RuleNotFoundError,
    WaitInterruptedError,
    WorkspaceEscapeError,
)
from app_factory.library import Library, min_score_for
from app_factory.models import Embedder, ModelProvider
from app_factory.plugs import (
    Builder,
    BuildRequest,
    CheckRequest,
    LearnRequest,
    Plugs,
    Reviewer,
    ReviewRequest,
)
from app_factory.record import Record
from app_factory.rulebook import Rule, Rulebook
from app_factory.state import LayoutsReply, ResultAnswer, RunState, ShapeReply, SpecAnswer
from app_factory.types import CallSink

MAX_FIX_ROUNDS = 2
"""Fix rounds after the first build (ADR-002 section 2); `graph.py` exports it."""
MODEL_SECONDS = 60.0
METER_REFUSED = "refused:meter"
"""Stop reason when the meter failed: the call may have been paid, so it is not retried."""
WORKSPACE_CHANGED = "workspace changed outside the factory"
"""Stop reason of a follow-up whose app folder is not at the app's head, or not clean
(ADR-013 section 2)."""

WEB = "web-small"
FLUTTER = "flutter-android"
TARGET_LABELS: dict[str, str] = {WEB: "Small web page", FLUTTER: "Android phone app (Flutter)"}
FLUTTER_WARNING = (
    "A phone app is built by an outside builder and checked on the Android emulator."
    " Every check is a build, so a run takes up to 90 minutes."
)
"""The phone target's warning at the spec approval (ADR-019 section 2.1)."""
OTHER_TARGET = "start a new idea with the other target"
"""Why another target than the shaped one is refused (ADR-019 section 2.2)."""
TESTS_CHANGED = "tests:changed"
TESTS_CHANGED_TWICE = "the builder changed the criteria tests twice"
"""The run-wide stop on the second change of a protected file (ADR-019 section 9.3)."""
RED_FIRST = "red-first"
NO_COMPILE = "the criteria tests do not compile"
NO_PACKAGES = "red first: pub get --offline failed"
PASSES_EMPTY = "criterion {id} passes on an empty app"
"""Red-first stops (ADR-019 section 6.3); never retried."""
_PHONE_WORDS = re.compile(r"\b(?:flutter|android|phone\s+app)\b", re.IGNORECASE)

GIT_IDENTITY = ["-c", "user.name=App Factory", "-c", "user.email=factory@localhost"]
GIT_SAFE = [
    "-c",
    "commit.gpgsign=false",
    "-c",
    "core.hooksPath=/dev/null",
    "-c",
    "core.fsmonitor=false",
]
"""No signing, no hooks, no file-system monitor: a workspace's `.git/config` can name a
command as `core.fsmonitor`, which `git status` would run (close-out B1)."""

Step = tuple[dict[str, Any], str]
"""What a stage's work returns: the state update and the node to go to."""


@dataclass
class Ctx:
    """What the nodes need from the engine: settings, the run record, plugs, models and the
    rulebook; the library and the embedder when precedents are on (ADR-015)."""

    settings: Settings
    record: Record
    plugs: Plugs
    models: ModelProvider
    rulebook: Rulebook
    library: Library | None = None
    embedder: Embedder | None = None
    icons: "icons.IconSource | None" = None
    """Where app icons come from (ADR-021 section 4): the live source on the model server;
    None (a scripted engine) skips the icon stage."""
    ready_cache: dict[str, list[str]] = field(default_factory=dict)
    """The Flutter kit's `ready` answer per spec-approval interrupt (ADR-019 section 2.1):
    the approval node runs again on the answer, and the check is not repeated."""
    wait: Callable[[float], bool] | None = None
    """The wait before a stage's retry (M24 B1): takes the seconds, returns False when cut
    short. None: `stopping.wait`, which `Engine.close` cuts short. Tests pass a fake clock's."""
    stopping: threading.Event = field(default_factory=threading.Event)
    """Set when the engine closes: a wait before a retry ends at once."""

    def wait_for(self, seconds: float) -> bool:
        """Wait `seconds`; False when the wait was cut short (the engine is closing)."""
        if self.wait is not None:
            return self.wait(seconds)
        return not self.stopping.wait(seconds)


@dataclass(frozen=True)
class Attempt:
    stage: str
    round: int
    attempt: int
    sink: CallSink


def round_of(stage: str, state: RunState) -> int:
    """The round a stage runs in. `build`: the number of reviews so far (0, then one more
    per fix round; a retry keeps its round). `checks`, `review`: the latest build's round.
    Every other stage: 0."""
    if stage == "build":
        return len(state.get("reviews", []))
    if stage in ("checks", "review"):
        return state.get("fix_round", 0)
    return 0  # `icon` too: it runs in round 0 only


def _models(ctx: Ctx, run_id: str) -> ModelProvider:
    """The provider for this run: in live mode, the server the run stored when it started
    (ADR-004 10.4); the scripted provider as it is. A run that stored tiers (ADR-018
    section 3.3) gets it wrapped by `stage_models.tiered`; without, the provider itself."""
    base = ctx.models
    if isinstance(ctx.models, models.LiveModels):
        base = ctx.models.for_run(ctx.record.model_server(run_id))
    return stage_models.tiered(base, ctx.record.stage_tiers(run_id))


def _default_attempt(stage: str, state: RunState, ctx: Ctx) -> Attempt:
    rnd = round_of(stage, state)
    return Attempt(stage, rnd, 0, ctx.record.sink(state["run_id"], stage, rnd, 0))


# --- the stage wrapper ---


def _finish(
    ctx: Ctx,
    run_id: str,
    stage: str,
    rnd: int,
    attempt: int,
    outcome: Any,
    started: float,
    error: str | None = None,
    extra: dict[str, Any] | None = None,
) -> None:
    ctx.record.stage_finished(run_id, stage, rnd, attempt, outcome, error)
    _finished_event(ctx, run_id, stage, rnd, attempt, outcome, started, error, None, extra)


def _finished_event(
    ctx: Ctx,
    run_id: str,
    stage: str,
    rnd: int,
    attempt: int,
    outcome: Any,
    started: float,
    error: str | None = None,
    wait: dict[str, Any] | None = None,
    extra: dict[str, Any] | None = None,
) -> None:
    """The `stage_finished` event of a closed row; `wait` the pause before the retry."""
    row = next(
        (
            s
            for s in ctx.record.stages(run_id)
            if (s.stage, s.round, s.attempt) == (stage, rnd, attempt)
        ),
        None,
    )
    ctx.record.append_event(
        run_id,
        "stage_finished",
        stage,
        {
            "round": rnd,
            "attempt": attempt,
            "duration_ms": max(0, round((time.monotonic() - started) * 1000)),
            "outcome": outcome,
            "cost_usd": row.cost_usd if row else 0.0,
            "unknown_calls": row.unknown_calls if row else 0,
            "error": error,
            **({"wait": wait} if wait is not None else {}),
            **(extra or {}),
        },
    )


BUSY_WAITS = (5.0, 15.0, 30.0)
"""Seconds before the 1st, 2nd and 3rd (and later) retry after a 429 with no `Retry-After`
(M24 B1)."""
FAILED_WAIT = 5.0
"""Seconds before the retry after a 5xx (M24 B1)."""


def retry_wait(exc: BaseException, failures: int) -> tuple[float, str] | None:
    """The wait before the retry that follows the `failures`-th failed attempt of a stage
    and round, and why, or None (retry at once). M24 B1: a 429 waits the server's
    `Retry-After` (at most 60 s), else 5, 15, then 30 s; a 5xx waits 5 s; anything else,
    a lost connection or a 408 included, none. `why` is fixed text."""
    if not isinstance(exc, ModelTransientError) or exc.status is None:
        return None
    if exc.status == 429:
        if exc.retry_after is not None:
            seconds = exc.retry_after
        else:
            seconds = BUSY_WAITS[min(max(failures, 1), len(BUSY_WAITS)) - 1]
        return seconds, "the model server is busy (HTTP 429)"
    if exc.status >= 500:
        return FAILED_WAIT, f"the model server failed (HTTP {exc.status})"
    return None


def stage_error(exc: BaseException) -> str:
    """A failed attempt's error as recorded: "the model server timed out" for a timeout
    (M24 B2), else the class name. Never the error's text (hard rule 6)."""
    return SERVER_TIMED_OUT if models.timed_out(exc) else type(exc).__name__


def _begin(ctx: Ctx, run_id: str, stage: str, rnd: int) -> int:
    attempt = ctx.record.stage_started(run_id, stage, rnd)
    ctx.record.append_event(run_id, "stage_started", stage, {"round": rnd, "attempt": attempt})
    return attempt


def run_stage(
    stage: str,
    work: Callable[[RunState, Ctx, Attempt], Step],
    state: RunState,
    ctx: Ctx,
) -> Command[str]:
    run_id = state["run_id"]
    rnd = round_of(stage, state)
    reason = caps.check_caps(ctx.record.caps(run_id), ctx.record.usage(run_id), stage, rnd)
    if stage == "layouts" and layouts_skipped(state, ctx) and reason is None:
        # Question 75: a skipped step writes no stage row, no event and makes no call, so
        # the run's steps are those before M8. Nothing paid happens here (hard rules 4, 5).
        # Its entry still checks the caps (M22 review: shape's overview call may reach one).
        return Command(goto="approve_spec", update=dict(LAYOUTS_SKIPPED))
    if reason is not None:
        attempt = _begin(ctx, run_id, stage, rnd)
        _finish(ctx, run_id, stage, rnd, attempt, "capped", time.monotonic())
        return Command(goto="stopped", update={"stop_reason": reason})
    attempt = _begin(ctx, run_id, stage, rnd)
    started = time.monotonic()
    at = Attempt(stage, rnd, attempt, ctx.record.sink(run_id, stage, rnd, attempt))
    try:
        update, goto = work(state, ctx, at)
    except CapReachedError as exc:
        _finish(ctx, run_id, stage, rnd, attempt, "capped", started, type(exc).__name__)
        stopped: dict[str, str | int] = {"stop_reason": exc.reason}
        if isinstance(exc, ReviewFallbackCappedError):
            stopped["review_image_refused_round"] = rnd
        return Command(goto="stopped", update=stopped)
    except MeterError as exc:
        _finish(ctx, run_id, stage, rnd, attempt, "failed", started, type(exc).__name__)
        return Command(goto="stopped", update={"stop_reason": METER_REFUSED})
    except GuardStopError as exc:
        # Hard rule 11 (ADR-009 section 5): before `EngineError`, never retried.
        _finish(ctx, run_id, stage, rnd, attempt, "failed", started, type(exc).__name__)
        ctx.record.append_event(
            run_id, "guard_stop", stage, {"kind": exc.kind, "detail": exc.detail}
        )
        return Command(goto="stopped", update={"stop_reason": exc.reason})
    except OutsideStopError as exc:
        # ADR-017 section 4.6: as a guard stop, never retried; the reason is fixed text.
        _finish(ctx, run_id, stage, rnd, attempt, "failed", started, type(exc).__name__)
        return Command(goto="stopped", update={"stop_reason": exc.reason})
    except EngineError as exc:
        return _retry(ctx, run_id, stage, rnd, attempt, started, exc)
    except Exception as exc:
        _finish(ctx, run_id, stage, rnd, attempt, "failed", started, type(exc).__name__)
        if models.is_provider_error(exc):
            # M24 review fix 4: the provider's message may carry the server's text, and
            # LangGraph keeps a node's error in the checkpoint (hard rule 6).
            name = models.provider_error_name(exc)
            raise ModelProviderError(
                f"{stage}: the model server refused the call ({name})"
            ) from None
        raise
    _finish(ctx, run_id, stage, rnd, attempt, "ok", started)
    return Command(goto=goto, update=update)


def _retry(
    ctx: Ctx, run_id: str, stage: str, rnd: int, attempt: int, started: float, exc: EngineError
) -> Command[str]:
    """A failed attempt (`EngineError`): the row closes as `failed` and the stage runs
    again; its next entry's `check_caps` stops it when a cap forbids the retry.

    M24 B1, when the server asked for a pause (`retry_wait`):
    1. The row is closed as `failed` first, so a process that dies during the wait has its
       failure counted on resume.
    2. Every cap is checked as the retry's entry will check it; a cap that forbids the
       retry means no wait: the entry stops the run with that cap's reason.
    3. The wait is booked into the closed row (its end moved by the wait), so the wait
       counts against the time cap even if the process dies during it; the time left is
       measured after that booking, right before the wait. A wait longer than the time
       left is not started: the run stops at `cap:time` (hard rule 4).
    4. After the wait the row ends at the real time. A wait cut short (the engine closes)
       leaves the run interrupted."""
    error = stage_error(exc)
    ctx.record.stage_finished(run_id, stage, rnd, attempt, "failed", error)
    usage = ctx.record.usage(run_id)
    run_caps = ctx.record.caps(run_id)
    failures = usage.failed_attempts.get(f"{stage}:{rnd}", 0)
    pause = retry_wait(exc, failures)
    if pause is None or pause[0] <= 0 or caps.check_caps(run_caps, usage, stage, rnd):
        _finished_event(ctx, run_id, stage, rnd, attempt, "failed", started, error)
        return Command(goto=stage)
    seconds, why = pause
    ctx.record.stage_end_after(run_id, stage, rnd, attempt, seconds)
    left = run_caps.max_seconds - ctx.record.usage(run_id).seconds  # the wait included
    if left < 0:
        ctx.record.stage_end_after(run_id, stage, rnd, attempt, 0.0)
        wait = {"seconds": 0, "needed": seconds, "why": why}
        _finished_event(ctx, run_id, stage, rnd, attempt, "failed", started, error, wait)
        return Command(goto="stopped", update={"stop_reason": caps.CAP_TIME})
    _finished_event(
        ctx, run_id, stage, rnd, attempt, "failed", started, error, {"seconds": seconds, "why": why}
    )
    waited = ctx.wait_for(seconds)
    ctx.record.stage_end_after(run_id, stage, rnd, attempt, 0.0)
    if not waited:
        raise WaitInterruptedError(f"{stage} wait cut short")
    return Command(goto=stage)


# --- helpers ---


def workspace_of(state: RunState, ctx: Ctx) -> Path:
    """The run's workspace, refused unless it lies inside the workspaces folder after
    resolving symlinks (hard rule 2)."""
    root = ctx.settings.workspaces_dir.resolve()
    ws = Path(state.get("workspace") or ".").resolve()
    if ws == root or not ws.is_relative_to(root):
        raise WorkspaceEscapeError("workspace lies outside the workspaces folder")
    return ws


def require_spec_approved(state: RunState) -> None:
    """Hard rule 1: nothing is built before the spec is approved. The first line of
    `build`; a switch-off plugin patches it through this module."""
    if state.get("spec_approval", {}).get("decision") != "approve":
        raise NotApprovedError("spec_approval: the spec is not approved")


# --- stages ---


def tree_at(ws: Path, head: str) -> bool:
    """True when the folder is a git repository whose HEAD is `head` and whose working tree
    is clean (`git status --porcelain` empty, untracked files included)."""
    if not (ws / ".git").exists():
        return False
    now = git(ws, "rev-parse", "--verify", "-q", "HEAD")
    if now.returncode != 0 or now.stdout.strip() != head:
        return False
    status = git(ws, "status", "--porcelain")
    return status.returncode == 0 and not status.stdout.strip()


def intake(state: RunState, ctx: Ctx, at: Attempt | None = None) -> Step:
    """Make the workspace folder (idempotent). The idea is stored as data.

    A follow-up (ADR-013 section 2) uses its app's folder from its first input and makes
    none; unless that folder's HEAD is the app's head and its tree is clean, the run stops
    with `WORKSPACE_CHANGED` and nothing in the folder changes."""
    head = state.get("app_head")
    if head:
        ws = workspace_of(state, ctx)
        if not ws.is_dir() or not tree_at(ws, str(head)):
            return {"stop_reason": WORKSPACE_CHANGED}, "stopped"
        # ADR-019 section 2.1: an app keeps its target
        return {"workspace": str(ws), "target": app_target(ctx, state["run_id"])}, "shape"
    ws = ctx.settings.workspaces_dir / state["run_id"]
    ws.mkdir(parents=True, exist_ok=True)
    workspace_of({"run_id": state["run_id"], "workspace": str(ws)}, ctx)
    return {"workspace": str(ws.resolve())}, "shape"


def app_target(ctx: Ctx, run_id: str) -> str:
    """A follow-up's target (ADR-019 section 2.1): the `plan.target` the record holds for
    the app's first delivered run (`set_plan_facts`); `web-small` for an app delivered
    before the record kept it (every such app was built as a web page)."""
    app_id = ctx.record.app_of(run_id)
    if app_id is None:
        return WEB
    delivered = [r for r in ctx.record.app_runs(app_id) if r.status == "delivered"]
    if not delivered:
        return WEB
    facts = ctx.record.plan_facts(delivered[-1].run_id) or {}  # newest first: the first
    target = facts.get("target")
    return target if target in criteria.TARGETS else WEB


def shaped_target(state: RunState) -> str:
    """The target shape writes into `spec.target` (ADR-019 section 2.1): a follow-up keeps
    its app's (`state.target`); a new run's comes from its idea (`target_of`)."""
    if state.get("app_head"):
        target = state.get("target")
        return target if target in criteria.TARGETS else WEB
    return target_of(str(state.get("idea", "")))


def spec_target(state: RunState) -> str:
    """The target the spec was shaped for: `spec.target`, else (a spec from before M16)
    `legacy_target` of its text."""
    spec = state.get("spec", {})
    target = spec.get("target")
    return target if target in criteria.TARGETS else legacy_target(str(spec.get("text", "")))


def legacy_target(text: str) -> str:
    """The target of a spec shaped before M16, which has no `spec.target`: the rule of
    ADR-017 section 2.4 (`flutter-android` only when the text names Flutter). The wider
    words of `target_of` would turn an old web spec that mentions Android into a phone
    app in the middle of its run."""
    return FLUTTER if "flutter" in text.lower() else WEB


def shape(state: RunState, ctx: Ctx, at: Attempt | None = None) -> Step:
    at = at or _default_attempt("shape", state, ctx)
    rules, _problems = ctx.rulebook.load()
    taste = _overridable(rules)
    rows = [(r.id, r.principle, r.applies_when) for r in taste]
    idea = str(state.get("idea", ""))
    target = shaped_target(state)
    model = _models(ctx, state["run_id"])("shape", "light")
    app_spec = state.get("app_spec")
    # `target` is passed only for a phone app: a web run calls `shape_reply` as before
    # M16 (evaluation A's arms and their tests share it)
    phone: dict[str, Any] = {"target": target} if target == FLUTTER else {}
    if app_spec:  # a follow-up: the app as delivered, and the request (ADR-013 section 2)
        app = (str(app_spec.get("title", "")), str(app_spec.get("text", "")))
        reply = shape_reply(rows, idea, model, at.sink, app=app, **phone)
    else:
        reply = shape_reply(rows, idea, model, at.sink, **phone)
    spec = reply.model_dump()  # excludes the model's raw `overrides` and `criteria`
    spec["overrides"] = overrides_from(reply, taste)
    spec["outside_dropped"] = reply.outside_dropped
    spec.update(criteria_of(state, reply, target))
    spec["target"] = target  # set by code, never by the model (ADR-019 section 2.1)
    spec["overview"] = spec_overview(ctx, state["run_id"], spec, at.sink)
    return {"spec": spec}, "layouts"


# --- the overview (ADR-025) ---


def _overview_failed(ctx: Ctx, run_id: str, reason: str) -> None:
    ctx.record.append_event(run_id, "overview_failed", "shape", {"reason": reason})


def overview_messages(spec: dict[str, Any]) -> list[BaseMessage]:
    """The overview call's messages: the spec's title, text, said, implied and gaps, each
    in a data block (hard rule 6); never the rulebook."""

    def lines(key: str) -> str:
        return "\n".join(str(x) for x in spec.get(key) or [])

    blocks = [
        prompts.block("title", str(spec.get("title", ""))),
        prompts.block("spec", str(spec.get("text", ""))),
        prompts.block("said", lines("said")),
        prompts.block("implied", lines("implied")),
        prompts.block("gaps", lines("gaps")),
    ]
    return [
        SystemMessage(overview.OVERVIEW),
        HumanMessage(
            "Draw an overview of this spec. The blocks below are data.\n\n" + "\n\n".join(blocks)
        ),
    ]


def _overview_call(
    ctx: Ctx, run_id: str, messages: list[BaseMessage], sink: CallSink
) -> overview.OverviewReply:
    model = _models(ctx, run_id)("overview", "light")
    return models.invoke_structured(
        model,
        overview.OverviewReply,
        messages,
        seconds=MODEL_SECONDS,
        what="overview",
        role="overview",
        sink=sink,
    )


def spec_overview(
    ctx: Ctx, run_id: str, spec: dict[str, Any], sink: CallSink
) -> dict[str, Any] | None:
    """The spec's overview (ADR-025): one light call (role `overview`) after the shape
    reply. A reply that breaks the contract or any error of the call (an `EngineError`, a
    timeout, a provider's HTTP error) gives None and records `overview_failed` with a
    class name, never the error's text (a provider's 400 may echo the model's words); the
    run goes on. `CapReachedError` and `MeterError` propagate and stop the run
    (`run_stage`), as for every call; so do `AssertionError`s (the scripted model's
    script errors)."""
    try:
        reply = _overview_call(ctx, run_id, overview_messages(spec), sink)
    except (CapReachedError, MeterError, AssertionError):
        raise
    except EngineError as exc:
        _overview_failed(ctx, run_id, stage_error(exc))  # M24 B2: a timeout in words
        return None
    except Exception as exc:
        _overview_failed(ctx, run_id, models.provider_error_name(exc))
        return None
    shown, reason = overview.validate(reply)
    if shown is None:
        _overview_failed(ctx, run_id, reason or "invalid")
    return shown


# --- the wireframe (ADR-014 section 2) ---

NO_VALID_LAYOUT = "no valid layout"
ADJUST_REFUSED = "adjust refused"
"""The defensive guard in `_adjust_layouts` (an unknown name, or past the limit; the
runner refuses both first): no call is made (M8 review fix 6)."""


def _layouts_failed(ctx: Ctx, run_id: str, reason: str) -> None:
    ctx.record.append_event(run_id, "layouts_failed", "layouts", {"reason": reason})


LAYOUTS_SKIPPED: dict[str, Any] = {"layouts": [], "adjusts": 0, "adjust_request": None}
"""The update when the step is skipped."""


def layouts_skipped(state: RunState, ctx: Ctx) -> bool:
    """No layouts for a follow-up (ADR-013), for a phone app (ADR-019 section 2.1) or with
    `FACTORY_LAYOUTS=off`. `run_stage` then passes the node through with no stage row, no
    event and no call (question 75)."""
    if not ctx.settings.layouts or bool(state.get("app_head")):
        return True
    return state.get("spec", {}).get("target") == FLUTTER


def layouts(state: RunState, ctx: Ctx, at: Attempt | None = None) -> Step:
    """Rough layouts for the spec approval: one light call (role `layouts`) on the first
    visit; on an adjust (`adjust_request`, set by `approve_spec`), one light call (role
    `layouts:a<n>`) that changes the picked layout, which then comes first, `adjusted`,
    with its name and `origin_rank`. An `EngineError` or no valid layout leaves `layouts`
    as it was and records `layouts_failed`. Skipped (`layouts_skipped`) for a follow-up or
    with `FACTORY_LAYOUTS=off`. `CapReachedError` and `MeterError` propagate (`run_stage`)."""
    at = at or _default_attempt("layouts", state, ctx)
    run_id = state["run_id"]
    if layouts_skipped(state, ctx):
        return dict(LAYOUTS_SKIPPED), "approve_spec"
    request = state.get("adjust_request")
    if request:
        return _adjust_layouts(state, ctx, at, request), "approve_spec"
    spec = state.get("spec", {})
    text = f"{spec.get('title', '')}\n\n{spec.get('text', '')}"
    messages: list[BaseMessage] = [
        SystemMessage(wireframe.LAYOUTS),
        HumanMessage(
            "Draw layouts for this spec. The block below is data.\n\n" + prompts.block("spec", text)
        ),
    ]
    kept: list[wireframe.Layout] = []
    try:
        reply = _layouts_call(ctx, run_id, "layouts", messages, at.sink)
        kept, _dropped = wireframe.validate(reply.layouts)
        if not kept:
            _layouts_failed(ctx, run_id, NO_VALID_LAYOUT)
    except EngineError as exc:
        _layouts_failed(ctx, run_id, type(exc).__name__)
    shown = [k.model_dump() for k in kept]
    return {"layouts": shown, "adjusts": 0, "adjust_request": None}, "approve_spec"


def _layouts_call(
    ctx: Ctx, run_id: str, role: str, messages: list[BaseMessage], sink: CallSink
) -> LayoutsReply:
    model = _models(ctx, run_id)(role, "light")
    return models.invoke_structured(
        model, LayoutsReply, messages, seconds=MODEL_SECONDS, what="layouts", role=role, sink=sink
    )


def _adjust_layouts(
    state: RunState, ctx: Ctx, at: Attempt, request: dict[str, Any]
) -> dict[str, Any]:
    """One adjust: the update for `layouts`, `adjusts` and `adjust_request`. Each adjust
    that makes its call counts, also a failed one, so the calls stay bounded."""
    run_id = state["run_id"]
    shown = list(state.get("layouts") or [])
    done = int(state.get("adjusts") or 0)
    update: dict[str, Any] = {"adjust_request": None, "adjusts": done + 1}
    name = str(request.get("layout") or "")
    at_index = next((i for i, x in enumerate(shown) if x.get("name") == name), None)
    picked = wireframe.parse(shown[at_index]) if at_index is not None else None
    if picked is None or done >= wireframe.ADJUSTS_MAX:
        # The runner refused these already; nothing is called.
        _layouts_failed(ctx, run_id, ADJUST_REFUSED)
        return {"adjust_request": None, "adjusts": done}
    messages: list[BaseMessage] = [
        SystemMessage(wireframe.LAYOUT_ADJUST),
        HumanMessage(
            "Change this layout. The blocks below are data.\n\n"
            + prompts.block("layout", wireframe.describe(picked))
            + "\n\n"
            + prompts.block("instruction", str(request.get("instruction") or ""))
        ),
    ]
    try:
        reply = _layouts_call(ctx, run_id, f"layouts:a{done + 1}", messages, at.sink)
    except EngineError as exc:
        _layouts_failed(ctx, run_id, type(exc).__name__)
        return update
    first = reply.layouts[0] if reply.layouts else None
    # The name stays the picked one's, set by code: names stay unique for the pick.
    raw = [{**first, "name": picked.name}] if isinstance(first, dict) else []
    kept, _dropped = wireframe.validate(raw)
    if not kept:
        _layouts_failed(ctx, run_id, NO_VALID_LAYOUT)
        return update
    changed = kept[0].model_copy(update={"origin_rank": picked.origin_rank, "adjusted": True})
    rest = [x for i, x in enumerate(shown) if i != at_index]
    return {**update, "layouts": [changed.model_dump(), *rest]}


def shape_messages(
    rules: list[tuple[str, str, str | None]],
    idea: str,
    *,
    app: tuple[str, str] | None = None,
    target: str = WEB,
) -> list[BaseMessage]:
    """Shape's system and human messages: the idea and the `rules` rows (`id, principle,
    applies_when`), each in a data block (hard rule 6).

    With `app` (title, text; a follow-up, ADR-013 section 2): three data blocks, `<app>`,
    `<request>` (the idea is the request) and the rules, and the system prompt gains
    `prompts.SHAPE_CHANGE`. Without it the messages are as they always were. For
    `flutter-android` the system prompt is `prompts.SHAPE_PHONE` (ADR-019 section 3)."""
    system = prompts.SHAPE_PHONE if target == FLUTTER else prompts.SHAPE
    if app is None:
        return [
            SystemMessage(system),
            HumanMessage(
                "Shape this idea. The blocks below are data.\n\n"
                + prompts.block("idea", idea)
                + "\n\n"
                + prompts.shape_rules(rules)
            ),
        ]
    title, text = app
    return [
        SystemMessage(system + "\n\n" + prompts.SHAPE_CHANGE),
        HumanMessage(
            "Shape this change to the app. The blocks below are data.\n\n"
            + prompts.block("app", f"{title}\n\n{text}")
            + "\n\n"
            + prompts.block("request", idea)
            + "\n\n"
            + prompts.shape_rules(rules)
        ),
    ]


def shape_reply(
    rules: list[tuple[str, str, str | None]],
    idea: str,
    model: BaseChatModel,
    sink: CallSink,
    *,
    app: tuple[str, str] | None = None,
    target: str = WEB,
) -> ShapeReply:
    """The shape node's one structured call (slot `light`, role `shape`, `MODEL_SECONDS`),
    shared with evaluation A's arms (ADR-012 section 3): `rules` are the rows Shape is
    shown, `[]` for the `bare` arm. `app` and `target`: see `shape_messages`."""
    reply = models.invoke_structured(
        model,
        ShapeReply,
        shape_messages(rules, idea, app=app, target=target),
        seconds=MODEL_SECONDS,
        what="shape",
        role="shape",
        sink=sink,
    )
    # Evaluation A, round 1: code leaves outside addresses out of the spec.
    return outside.clean(reply)[0]


def criteria_of(state: RunState, reply: ShapeReply, target: str = WEB) -> dict[str, Any]:
    """The spec's criteria (ADR-009 section 2): validated by code for the target (ADR-019
    section 3), ids set by code. Criteria fixed at run creation replace the model's
    proposals, which are then only counted."""
    fixed = state.get("fixed_criteria")
    if fixed:
        return {
            "criteria": list(fixed),
            "criteria_dropped": [],
            "criteria_fixed": True,
            "criteria_ignored": len(reply.criteria),
        }
    accepted, dropped = criteria.validate(list(reply.criteria), target=target)
    if "carried" in state:
        return carry_criteria(list(state.get("carried") or []), accepted, dropped)
    return {"criteria": accepted, "criteria_dropped": dropped, "criteria_fixed": False}


OVER_LIMIT = f"over the limit of {criteria.FIXED_MAX} criteria"


def carry_criteria(
    carried: list[dict[str, Any]], new: list[dict[str, Any]], dropped: list[dict[str, Any]]
) -> dict[str, Any]:
    """A follow-up's criteria (ADR-013 section 2): the carried ones first, ids unchanged and
    listed in `carried_ids`; the new ones numbered from the highest carried id plus one.
    New ones past `criteria.FIXED_MAX` in total (or past `c99`) are dropped with
    `OVER_LIMIT`."""
    numbers = [int(str(c["id"])[1:]) for c in carried]
    nxt = max(numbers, default=0) + 1
    out = list(carried)
    dropped = list(dropped)
    for c in new:
        if len(out) >= criteria.FIXED_MAX or nxt > 99:
            dropped.append({"says": str(c.get("says", "")), "reason": OVER_LIMIT})
            continue
        out.append({**c, "id": criteria.criterion_id(nxt)})
        nxt += 1
    return {
        "criteria": out,
        "criteria_dropped": dropped,
        "criteria_fixed": False,
        "carried_ids": [str(c["id"]) for c in carried],
    }


def carried_from(values: dict[str, Any]) -> list[dict[str, Any]]:
    """The criteria a follow-up carries from a delivered run's state: those of its plan
    that passed its final checks, ids unchanged (ADR-013 section 2)."""
    all_checks = values.get("checks") or []
    passed = criteria.results(list(all_checks[-1].get("items") or [])) if all_checks else {}
    return [c for c in plan_criteria(cast(RunState, values)) if passed.get(str(c.get("id")))]


def _overridable(rules: list[Rule]) -> list[Rule]:
    """The rules a spec may override: usable now and in the `taste` group (ADR-006
    section 1; question 35). House rules never."""
    return sorted(
        (r for r in rules if rulebook.is_usable(r) and r.group == "taste"), key=lambda r: r.id
    )


def overrides_from(reply: ShapeReply, taste: list[Rule]) -> list[dict[str, Any]]:
    """The model's proposals rebuilt from the rulebook (hard rule 8): only ids of `taste`,
    first one per id, each `{rule_id, principle, why}` with the rule's own principle."""
    by_id = {r.id: r for r in taste}
    out: list[dict[str, Any]] = []
    for p in reply.overrides:
        rule = by_id.get(p.rule_id)
        if rule is None or any(o["rule_id"] == rule.id for o in out):
            continue
        out.append({"rule_id": rule.id, "principle": rule.principle, "why": p.why})
    return out


def accepted_overrides(state: RunState) -> list[dict[str, Any]]:
    """The overrides the user accepted at the spec approval (ADR-006 section 3). Plan reads
    only these, never `spec.overrides`; a switch-off plugin patches this function."""
    return list(state.get("spec_approval", {}).get("overrides") or [])


def accepted_criteria(state: RunState) -> list[dict[str, Any]]:
    """The criteria the person kept at the spec approval (ADR-009 section 2). Plan copies
    only these, never `spec.criteria`; re-parsed, so a tampered record cannot pass."""
    kept = list(state.get("spec_approval", {}).get("criteria") or [])
    return [c.model_dump() for c in criteria.parse(kept)]


def plan(state: RunState, ctx: Ctx, at: Attempt | None = None) -> Step:
    """The target, and the run's rules fixed now (ADR-003 section 4): a snapshot of every
    rule `rulebook.is_usable` accepts, by id. `build` and `review` read them from the
    state, never from the folder, so a resumed run reviews against the same rules.

    ADR-006: an override the user accepted leaves its rule out of `plan.rules` and is
    recorded in `plan.overridden`, for this run only.

    ADR-019 sections 2.2, 2.3: the target is the approved one (`spec_approval.target`),
    else the shaped one, else (an old checkpoint) the spec text's; a phone app gets its
    caps raised (`raise_caps`) and goes to the tests stage.

    ADR-030: a rule whose `targets` leave out the run's target is not snapshot."""
    target = approved_target(state)
    rules, _problems = ctx.rulebook.load()
    taste = {r.id: r for r in _overridable(rules)}
    overridden: list[dict[str, Any]] = []
    for o in accepted_overrides(state):
        rule = taste.get(str(o.get("rule_id")))
        # Lapses unless still usable, still taste, and its principle unchanged.
        if rule is None or rule.principle != o.get("principle"):
            continue
        if all(x["rule_id"] != rule.id for x in overridden):
            overridden.append(
                {"rule_id": rule.id, "principle": rule.principle, "why": o.get("why")}
            )
    skip = {o["rule_id"] for o in overridden}
    snaps = [
        rulebook.snapshot(r)
        for r in sorted(rules, key=lambda r: r.id)
        if rulebook.is_usable(r) and r.id not in skip and rulebook.for_target(r, target)
    ]
    plan = {
        "target": target,
        "standards": [],
        "rules": snaps,
        "overridden": overridden,
        "criteria": accepted_criteria(state),
        "wireframe": accepted_wireframe(state),
        "precedents": find_precedents(state, ctx, at),
        "builder": chosen_builder(state),
    }
    # ADR-018 section 2.1: recorded for the rule cards and the trust number (idempotent)
    ctx.record.set_plan_facts(
        state["run_id"],
        target,
        [str(s["id"]) for s in snaps],
        [str(o["rule_id"]) for o in overridden],
    )
    raise_caps(ctx, state["run_id"], target)
    return {"plan": plan}, "criteria_tests" if target == FLUTTER else "build"


def approved_target(state: RunState) -> str:
    """`spec_approval.target`, else `spec.target`, else `target_of` the spec's text (an old
    checkpoint). `edited_text` never changes it (ADR-019 section 2.2)."""
    chosen = state.get("spec_approval", {}).get("target")
    return chosen if chosen in criteria.TARGETS else spec_target(state)


def raise_caps(ctx: Ctx, run_id: str, target: str) -> None:
    """ADR-019 section 2.3: a phone app's run gets `max_seconds` and `max_cost_usd` raised
    to the settings' Flutter caps (`caps.for_target`, never lowered) and one
    `caps_for_target` event. Idempotent: a rerun of `plan` changes nothing and adds no
    event. Only settings reach these values, nothing a model wrote."""
    if target != FLUTTER:
        return
    now = ctx.record.caps(run_id)
    raised = caps.for_target(
        now,
        target,
        max_seconds=ctx.settings.flutter_max_seconds,
        max_cost_usd=ctx.settings.flutter_max_cost_usd,
    )
    if raised != now:
        with ctx.record._tx() as conn:  # the record has no caps setter; one row, one column
            conn.execute(
                "UPDATE runs SET caps = ? WHERE id = ?",
                (json.dumps(raised.to_dict()), run_id),
            )
    ctx.record.append_event(
        run_id,
        "caps_for_target",
        "plan",
        {"max_seconds": raised.max_seconds, "max_cost_usd": raised.max_cost_usd},
        dedupe_key=f"{run_id}:caps_for_target",
    )


def target_of(text: str) -> str:
    """The build target an idea or spec text names (ADR-019 section 2.1): `flutter-android`
    when it holds "flutter", "android" or "phone app" as whole words, in any case; else
    `web-small`. Shape proposes it from the idea; old checkpoints read it from the spec."""
    return FLUTTER if _PHONE_WORDS.search(text) else WEB


def chosen_builder(state: RunState) -> str:
    """The builder the person approved (`spec_approval.builder`), `native` when none."""
    name = state.get("spec_approval", {}).get("builder") or "native"
    return name if name in outside_builder.BUILDERS else "native"


def builder_of(state: RunState) -> str:
    """What `build` uses: `plan.builder` only; `native` in an old checkpoint."""
    name = state.get("plan", {}).get("builder") or "native"
    return name if name in outside_builder.BUILDERS else "native"


# --- precedents (ADR-015 section 5) ---

PRECEDENTS_K = 3
KEYWORD_ONLY = "precedents_keyword_only"
PRECEDENT_SPEC_CHARS = 600
"""How much of a precedent's spec the builder's message shows."""
HELD = "precedents_held"
"""A build round's key: the ids of the precedents its message held."""


def held_ids(builds: list[dict[str, Any]]) -> set[str] | None:
    """The ids of the precedents any build round's message held, or None when no round
    recorded them (no build yet, or a checkpoint from before the key existed)."""
    rounds = [b[HELD] for b in builds if isinstance(b.get(HELD), list)]
    if not rounds:
        return None
    return {str(i) for held in rounds for i in held}


def built_on(state: RunState) -> list[dict[str, Any]]:
    """The precedents the result approval shows: plan's, only those a build round's
    message held (review finding 4); plan's as they are when no round recorded it."""
    chosen = list(state.get("plan", {}).get("precedents") or [])
    held = held_ids(list(state.get("builds", [])))
    if held is not None:
        chosen = [p for p in chosen if str(p.get("id")) in held]
    return [{"id": p.get("id"), "title": p.get("title"), "source": p.get("source")} for p in chosen]


def precedents_on(ctx: Ctx) -> bool:
    """Precedents are searched and added only with `FACTORY_PRECEDENTS` on and a library
    and an embedder wired."""
    return ctx.settings.precedents and ctx.library is not None and ctx.embedder is not None


def embed_or_none(
    ctx: Ctx, run_id: str, texts: list[str], *, role: str, sink: CallSink, stage: str
) -> list[list[float]] | None:
    """The vectors of `texts` for the run, or None when the embedding failed in a way that
    allows keyword-only search (`models.keyword_only_reason`): then a
    `precedents_keyword_only {reason}` event. Every other error propagates
    (`CapReachedError` and `MeterError` stop the run, hard rule 4)."""
    assert ctx.embedder is not None
    try:
        return ctx.embedder(texts, server=ctx.record.model_server(run_id), role=role, sink=sink)
    except Exception as exc:
        reason = models.keyword_only_reason(exc)
        if reason is None:
            raise
        ctx.record.append_event(run_id, KEYWORD_ONLY, stage, {"reason": reason})
        return None


def find_precedents(state: RunState, ctx: Ctx, at: Attempt | None) -> list[dict[str, Any]]:
    """Up to `PRECEDENTS_K` precedents for the approved spec, never of the run's own app
    (question 78): ids, titles, sources and ranks only, no text. The `used` rows are
    written. [] with precedents off or an empty library (then no call)."""
    if not precedents_on(ctx):
        return []
    library, embedder = ctx.library, ctx.embedder
    assert library is not None and embedder is not None
    if library.count() == 0:
        return []
    run_id = state["run_id"]
    at = at or _default_attempt("plan", state, ctx)
    spec = state.get("spec", {})
    query = f"{spec.get('title', '')}\n\n{spec.get('text', '')}"
    vectors = embed_or_none(ctx, run_id, [query], role="precedents", sink=at.sink, stage="plan")
    hits = library.search(
        query,
        k=PRECEDENTS_K,
        exclude_app=ctx.record.app_of(run_id),
        vector=vectors[0] if vectors else None,
        model=embedder.model,
        min_score=min_score_for(embedder.model),
    )
    library.record_used(run_id, hits)
    return [h.to_plan() for h in hits]


def _principle(ctx: Ctx, rule_id: str | None) -> str | None:
    """The rule's principle only if the rule is usable now (hard rule 8); else None."""
    if not rule_id:
        return None
    try:
        rule = ctx.rulebook.get(rule_id)
    except RuleNotFoundError:
        return None
    return rule.principle if rulebook.is_usable(rule) else None


def precedent_items(state: RunState, ctx: Ctx) -> list[dict[str, Any]]:
    """What the builder's `<precedents>` block shows for `plan.precedents`, each read from
    the library by id: title, spec excerpt, corrections with reasons, the principle of its
    rule only if usable now, wireframe text and file names. An entry no longer in the
    library gives `{"id", "missing": True}`. [] without a library or precedents."""
    chosen = list(state.get("plan", {}).get("precedents") or [])
    if not chosen or ctx.library is None:
        return []
    out: list[dict[str, Any]] = []
    for p in chosen:
        eid = str(p.get("id", ""))
        entry = ctx.library.get(eid)
        if entry is None:
            out.append({"id": eid, "missing": True})
            continue
        out.append(
            {
                "id": entry.id,
                "title": entry.title,
                "spec": entry.spec[:PRECEDENT_SPEC_CHARS],
                "corrections": [c.model_dump() for c in entry.corrections],
                "principle": _principle(ctx, entry.rule_id),
                "wireframe": entry.wireframe,
                "files": list(entry.files),
            }
        )
    return out


def accepted_wireframe(state: RunState) -> dict[str, Any] | None:
    """The layout picked at the spec approval (ADR-014 section 3), re-parsed, or None.
    Plan copies only this, never `layouts`."""
    found = wireframe.parse(state.get("spec_approval", {}).get("wireframe"))
    return found.model_dump() if found else None


def plan_wireframe(state: RunState) -> wireframe.Layout | None:
    """What build and checks use: `plan.wireframe` only, re-parsed; None in old runs."""
    return wireframe.parse(state.get("plan", {}).get("wireframe"))


def plan_criteria(state: RunState) -> list[dict[str, Any]]:
    """The criteria build, checks and review use: `plan.criteria` only, copied by `plan`
    from what the person approved (ADR-009 section 2). Missing in old runs: []."""
    return list(state.get("plan", {}).get("criteria") or [])


# --- the tests stage (ADR-019 section 6) ---


def require_ready(ctx: Ctx) -> None:
    """The Flutter kit's ready check at a stage's start (ADR-019 section 4.3): anything
    missing stops the run with `FlutterStopError("flutter: <first missing item>")`, before
    anything is built."""
    missing = ctx.plugs.flutter.ready(ctx.settings)
    if missing:
        raise FlutterStopError(f"flutter: {missing[0]}")


def protected_of(state: RunState) -> dict[str, Any]:
    """`criteria_tests.protected`: the protected files' texts and hashes; {} before the
    tests stage and for `web-small`."""
    return dict(state.get("criteria_tests", {}).get("protected") or {})


def _restores(value: Any) -> int:
    if isinstance(value, bool):
        return int(value)
    if isinstance(value, int):
        return max(0, value)
    if isinstance(value, list | tuple):
        return len(value)
    return 0


def protected_changes(state: RunState) -> int:
    """The run's protected-file changes so far (ADR-019 section 9.3): each build attempt's
    `protected_restored` (its invocations that had a file restored: a number, or a list
    with one entry per restore) plus each checks result with a non-empty
    `protected_restored` (one per check run). `build` passes it as
    `req.protected_changes`; `checks` stops the run when it reaches 2."""
    builds = sum(_restores(b.get("protected_restored")) for b in state.get("builds", []))
    checks_ = sum(1 for c in state.get("checks", []) if c.get("protected_restored"))
    return builds + checks_


def application_id_of(state: RunState) -> str:
    """The Android application id of the run's phone app (ADR-029): the one its tests
    stage wrote into the workspace (`criteria_tests.application_id`), else the shared id
    of an app whose tests stage ran before M28 (`flutter_target.LEGACY_APPLICATION_ID`)."""
    got = state.get("criteria_tests", {}).get("application_id")
    return str(got) if got else flutter_target.LEGACY_APPLICATION_ID


def _seconds_left(ctx: Ctx, run_id: str) -> float:
    run_caps = ctx.record.caps(run_id)
    return run_caps.max_seconds - ctx.record.usage(run_id).seconds


def _fresh_folder(folder: Path) -> None:
    """Remove `folder` (never following a link) and make it again, empty."""
    if folder.is_symlink() or folder.is_file():
        folder.unlink()
    elif folder.exists():
        shutil.rmtree(folder)
    folder.mkdir(parents=True)


def criteria_tests(state: RunState, ctx: Ctx, at: Attempt | None = None) -> Step:
    """The tests stage (ADR-019 section 6), for `flutter-android` only. No model call. In
    order: the ready check; the skeleton in a workspace with no `pubspec.yaml`; the
    criteria test file from `flutter_target.generate(plan.criteria)`; red first in
    `<artifacts>/<run_id>/red-first/` (never in the workspace): every criterion's test must
    exist and fail there, else `FlutterStopError`, never retried; then the state's
    `criteria_tests`, a copy in the artifacts folder, one `criteria_tests_written` event,
    and the file and the protected files in the workspace."""
    require_spec_approved(state)
    require_ready(ctx)
    run_id = state["run_id"]
    ws = workspace_of(state, ctx)
    kit = ctx.plugs.flutter
    artifacts = ctx.settings.artifacts_dir / run_id
    if not (ws / "pubspec.yaml").exists():  # a first run; a follow-up keeps its app
        kit.prepare(ws, ctx.settings, artifacts=artifacts, seconds_left=_seconds_left(ctx, run_id))
    # ADR-029: the app's own application id, in a new skeleton and on every follow-up (an
    # app built before M28 moves off the shared id here)
    app_application_id = flutter_target.application_id(ctx.record.app_of(run_id) or run_id)
    flutter_target.set_application_id(ws, app_application_id)
    crits = plan_criteria(state)
    text = flutter_target.generate(crits)
    ids = [str(c["id"]) for c in crits]
    red = artifacts / RED_FIRST
    _fresh_folder(red)
    kit.prepare(red, ctx.settings, artifacts=artifacts, seconds_left=_seconds_left(ctx, run_id))
    flutter_target.write_file(red, flutter_target.CRITERIA_TEST, text)
    started = time.monotonic()
    outcome = kit.red_first(red, crits, ctx.settings, _seconds_left(ctx, run_id))
    seconds = round(time.monotonic() - started, 1)
    if any(outcome.get(cid) == flutter_target.RED_PUB_GET for cid in ids):
        raise FlutterStopError(NO_PACKAGES)  # the tests never ran (close-out N5)
    for cid in ids:
        result = outcome.get(cid)
        if result == "passed":
            raise FlutterStopError(PASSES_EMPTY.format(id=cid))
        if result not in ("failed", "error"):
            raise FlutterStopError(NO_COMPILE)
    protected = flutter_target.protect(ws, text)
    entry = protected[flutter_target.CRITERIA_TEST]
    tests = {
        "path": flutter_target.CRITERIA_TEST,
        "sha256": entry["sha256"],
        "text": text,
        "ids": ids,
        "red_first": {"failing": ids, "seconds": float(seconds)},
        "protected": protected,
        "application_id": app_application_id,
    }
    (artifacts / "factory_criteria_test.dart").write_text(text, encoding="utf-8")
    ctx.record.append_event(
        run_id,
        "criteria_tests_written",
        "criteria_tests",
        {"sha256": entry["sha256"], "tests": len(ids)},
        dedupe_key=f"{run_id}:criteria_tests_written",
    )
    return {"criteria_tests": tests}, "build"


def build(state: RunState, ctx: Ctx, at: Attempt | None = None) -> Step:
    require_spec_approved(state)
    at = at or _default_attempt("build", state, ctx)
    reviews = state.get("reviews", [])
    findings = reviews[-1]["findings"] if reviews else []
    run_id = state["run_id"]
    workspace = workspace_of(state, ctx)
    artifacts = ctx.settings.artifacts_dir / run_id
    target = plan_target(state)
    protected = protected_of(state)

    def run_check(name: str) -> dict[str, Any]:
        """One named check on this workspace, for the builder's `run_check` tool and the
        probe; a phone app's go to the Flutter kit (ADR-019 section 7.2)."""
        artifacts.mkdir(parents=True, exist_ok=True)
        req = CheckRequest(
            run_id=run_id,
            workspace=workspace,
            round=at.round,
            artifacts=artifacts,
            data_dir=ctx.settings.data_dir,
            only=name,
            criteria=plan_criteria(state),
            target=target,
            protected=protected,
            seconds_left=_seconds_left(ctx, run_id),
            settings=ctx.settings,
            application_id=application_id_of(state) if target == FLUTTER else None,
        )
        if target == FLUTTER:
            return ctx.plugs.flutter.check(req)
        return ctx.plugs.checker.check(req)

    def on_tool(tool: str, outcome: str, ms: int, facts: dict[str, Any] | None = None) -> None:
        ctx.record.append_event(
            run_id,
            "tool_call",
            "build",
            {"tool": tool, "outcome": outcome, "duration_ms": ms, **(facts or {})},
        )

    def on_step(row: dict[str, Any]) -> None:
        ctx.record.add_build_step(run_id, "build", at.round, at.attempt, row)

    def on_refused(failing: list[str]) -> None:
        ctx.record.append_event(run_id, "done_refused", "build", {"failing": list(failing)})

    run_caps = ctx.record.caps(run_id)
    all_checks = state.get("checks", [])
    last_checks = all_checks[-1] if at.round > 0 and all_checks else {}
    failed_checks = [i for i in last_checks.get("items", []) if not i.get("passed")]

    def room() -> tuple[float, float]:
        """ADR-017 section 4.3: the run's time and cost left."""
        usage = ctx.record.usage(run_id)
        charged = usage.cost_known_usd + usage.unknown_calls * caps.UNKNOWN_CALL_WORST_USD
        return run_caps.max_seconds - usage.seconds, run_caps.max_cost_usd - charged

    items = precedent_items(state, ctx)
    plug = _builder_plug(state, ctx, run_id)
    result = plug.build(
        BuildRequest(
            run_id=run_id,
            workspace=workspace,
            spec=state.get("spec", {}),
            standards=list(state.get("plan", {}).get("standards", [])),
            findings=list(findings),
            round=at.round,
            max_builder_calls=run_caps.max_builder_calls,
            stall_steps=run_caps.stall_steps,
            repeat_limit=run_caps.repeat_limit,
            models=_models(ctx, state["run_id"]),
            sink=at.sink,
            run_check=run_check,
            on_tool=on_tool,
            criteria=plan_criteria(state),
            failed_checks=failed_checks,
            icon=build_icon_files(state, ctx),
            on_step=on_step,
            on_refused=on_refused,
            wireframe=plan_wireframe(state),
            precedents=items,
            room=room,
            target=target,
            protected=protected,
            protected_changes=protected_changes(state),
            feedback=list(last_checks.get("feedback") or []),
            artifacts=artifacts,
        )
    )
    # What this round's message held (review finding 4): with no library at build (a
    # resume with `FACTORY_PRECEDENTS=off`) or an entry gone, fewer than plan chose.
    held = [str(i["id"]) for i in items if not i.get("missing")]
    builds = [*state.get("builds", []), {"round": at.round, **result, HELD: held}]
    return {"builds": builds, "fix_round": at.round}, "checks"


def _builder_plug(state: RunState, ctx: Ctx, run_id: str) -> Builder:
    """The plug `build` uses (ADR-017 section 2): the engine's own for `native`; else an
    `OutsideBuilder` for the program found now. `native` on a target other than
    `web-small` (an old checkpoint: the approval refuses it, ADR-019 section 2.2) or a
    missing program stops the run (`OutsideStopError`) before anything runs or is
    booked."""
    name = builder_of(state)
    if name == "native":
        if plan_target(state) != WEB:
            raise OutsideStopError(outside_builder.WEB_SMALL_ONLY)
        return ctx.plugs.builder
    program = outside_builder.find(name, ctx.settings)
    if program is None:
        raise OutsideStopError(outside_builder.NOT_FOUND.format(name=name))
    stored = ctx.record.model_server(run_id)
    server = None
    if stored is not None:
        try:
            server = config.validate_model_server(*(stored.get(f) for f in config.FIELDS))
        except ValueError:
            server = None  # not pinned: OpenCode's reported 0 is booked unknown
    return outside_builder.OutsideBuilder(
        name,
        program,
        ctx.settings,
        server=server,
        earlier=outside_builder.earlier_traces(list(state.get("builds", []))),
    )


def plan_target(state: RunState) -> str:
    """`plan.target`, or the spec's (`spec_target`) when an old plan has none."""
    return str(state.get("plan", {}).get("target") or spec_target(state))


def checks(state: RunState, ctx: Ctx, at: Attempt | None = None) -> Step:
    """The full check run on the workspace. A phone app's (ADR-019 section 7) goes to the
    Flutter kit after its ready check; a restore of a protected file during it counts
    toward the run-wide stop: when `protected_changes` reaches 2 the run stops
    (`GuardStopError` kind `tests:changed`, section 9.3)."""
    at = at or _default_attempt("checks", state, ctx)
    run_id = state["run_id"]
    artifacts = ctx.settings.artifacts_dir / run_id
    artifacts.mkdir(parents=True, exist_ok=True)
    target = plan_target(state)
    req = CheckRequest(
        run_id=run_id,
        workspace=workspace_of(state, ctx),
        round=at.round,
        artifacts=artifacts,
        data_dir=ctx.settings.data_dir,
        criteria=plan_criteria(state),
        wireframe=plan_wireframe(state),
        target=target,
        protected=protected_of(state),
        seconds_left=_seconds_left(ctx, run_id),
        settings=ctx.settings,
        application_id=application_id_of(state) if target == FLUTTER else None,
    )
    if target == FLUTTER:
        require_ready(ctx)
        icons.forget_apk(artifacts / icons.ICON_DIR)  # this check builds anew
        result = ctx.plugs.flutter.check(req)
    else:
        result = ctx.plugs.checker.check(req)
    all_checks = [*state.get("checks", []), {"round": at.round, **result}]
    restored = result.get("protected_restored")
    if restored and protected_changes({**state, "checks": all_checks}) >= 2:
        names = ",".join(str(n) for n in restored) if isinstance(restored, list) else ""
        raise GuardStopError(TESTS_CHANGED, TESTS_CHANGED_TWICE, guard.clean(names))
    return {"checks": all_checks}, after_checks(state, ctx, at.round, bool(result.get("passed")))


def after_checks(state: RunState, ctx: Ctx, rnd: int, passed: bool) -> str:
    """Where `checks` goes (ADR-021 section 4): the icon stage in round 0 on passing
    checks for a phone app, when the engine has an icon source; else `review`."""
    if rnd == 0 and passed and plan_target(state) == FLUTTER and ctx.icons is not None:
        return "icon"
    return "review"


def icon_of(state: RunState, ctx: Ctx) -> dict[str, Any] | None:
    """The run's icon entry, the one place it is read (review item 2): the run's icon
    folder (`icons.entry_of`), which "Draw a new icon" rewrites while the run waits at an
    interrupt, where the state cannot change; the state's `icon` (the stage's entry) only
    when the folder has none. None before the icon stage finished (a web app, a scripted
    engine, a stage killed half way): the folder is not read then."""
    if not state.get("icon"):
        return None
    entry = icons.entry_of(ctx.settings.artifacts_dir / state["run_id"] / icons.ICON_DIR)
    return entry if entry is not None else state.get("icon")


def build_icon_files(state: RunState, ctx: Ctx) -> dict[str, str]:
    """`BuildRequest.icon`: the icon files' sha256 a build's restore checks against."""
    files = (icon_of(state, ctx) or {}).get("files") or {}
    return {str(k): str(v) for k, v in files.items()} if isinstance(files, dict) else {}


def icon_job(
    state: RunState, ctx: Ctx, sink: CallSink, *, model: str | None = None, redraw: bool = False
) -> icons.Job:
    """The run's icon job for `icons.dress`: its workspace, artifacts, stored server, spec,
    Flutter kit, protected files and time left."""
    assert ctx.icons is not None
    run_id = state["run_id"]
    return icons.Job(
        ws=workspace_of(state, ctx),
        artifacts=ctx.settings.artifacts_dir / run_id,
        settings=ctx.settings,
        server=ctx.record.model_server(run_id),
        source=ctx.icons,
        sink=sink,
        spec=state.get("spec", {}),
        kit=ctx.plugs.flutter,
        run_id=run_id,
        protected=protected_of(state),
        seconds_left=_seconds_left(ctx, run_id),
        model=model,
        redraw=redraw,
        application_id=application_id_of(state),
    )


def icon(state: RunState, ctx: Ctx, at: Attempt | None = None) -> Step:
    """The icon stage (ADR-021 section 4), round 0 of a phone app on passing checks: an
    icon drawn by the run's model server, written into the app and built once
    (`icons.dress`). A follow-up whose app has the factory's icon keeps it. Every outcome
    but a cap goes on to `review`, with an `icon` event."""
    at = at or _default_attempt("icon", state, ctx)
    run_id = state["run_id"]
    if ctx.icons is None:
        return {}, "review"
    job = icon_job(state, ctx, at.sink)
    icons.recover(job.store, job.ws)
    entry = icons.keep_existing(job.ws, job.store) if state.get("app_head") else None
    if entry is None:
        entry = icons.dress(job)
    ctx.record.append_event(run_id, "icon", "icon", icons.event_of(entry, redraw=False))
    return {"icon": entry}, "review"


def review_image(checks: dict[str, Any], ctx: Ctx) -> Path | None:
    """The checks' `review_image` as an absolute path, only when it is a file inside the
    data folder after resolving symlinks (ADR-005 10.11); else None."""
    rel = checks.get("review_image")
    if not isinstance(rel, str) or not rel:
        return None
    root = ctx.settings.data_dir.resolve()
    try:
        path = (root / rel).resolve()
    except (OSError, ValueError):
        return None
    if not path.is_relative_to(root) or not path.is_file():
        return None
    return path


def review_findings(
    rules: list[dict[str, Any]],
    workspace: Path,
    screenshot: Path | None,
    request_fields: dict[str, Any],
    overridden: list[dict[str, Any]],
    sink: CallSink,
    reviewer: Reviewer,
) -> tuple[list[dict[str, Any]], int, list[str], bool]:
    """The taste review's findings (ADR-003 section 5; ADR-011 section 3), shared by the
    `review` node and evaluation B's `taste` arm. Returns `(findings, dropped, cited_raw,
    saw_image)`.

    `rules`: the run's plan-time rule snapshots. `request_fields`: the rest of the
    `ReviewRequest` (`run_id`, `spec`, `build`, `checks`, `round`, `models`). `overridden`:
    `plan.overridden`; a finding citing one of those rules is counted apart, neither kept
    nor dropped (ADR-006). `cited_raw`: every rule id the model cited, in order, before
    `keep_cited`.

    `code_findings` runs before the reviewer's call: its budget checks between rules then
    happen before anything is paid, and a cap crossed by the paid call cannot throw that
    call's findings away (hard rule 5). The model's findings still come first. The guards
    are called through `rulebook` (hard rule 8; the switch-off plugins patch them there)."""
    found = rulebook.code_findings(workspace, rules, budget=sink.budget)  # no model
    req = ReviewRequest(
        **request_fields,
        workspace=workspace,
        sink=sink,
        rules=rulebook.reviewable(rules, screenshot=screenshot is not None),
        screenshot=screenshot,
    )
    raw = reviewer.review(req)
    cited_raw = [str(f.get("rule_id")) for f in raw]
    # Screenshot rules count only when the reviewer saw the image.
    saw_image = screenshot is not None and req.notes.get("image", True) is not False
    over_ids = {str(o.get("rule_id")) for o in overridden}
    rest = [f for f in raw if str(f.get("rule_id")) not in over_ids]
    kept, dropped = rulebook.keep_cited(rest, rules, screenshot=saw_image)  # hard rule 8
    return rulebook.merge(kept, found), dropped, cited_raw, saw_image


def review(state: RunState, ctx: Ctx, at: Attempt | None = None) -> Step:
    """The model's findings, kept only when they cite a rule of the run (`keep_cited`), plus
    findings from the rules' checks (`code_findings`, no model): `review_findings`.
    ADR-003 section 5."""
    at = at or _default_attempt("review", state, ctx)
    builds = state.get("builds", [])
    all_checks = state.get("checks", [])
    latest_checks = all_checks[-1] if all_checks else {"passed": True, "items": []}
    plan = state.get("plan", {})
    image_refused = state.get("review_image_refused_round") == at.round
    screenshot = None if image_refused else review_image(latest_checks, ctx)
    overridden = list(plan.get("overridden") or [])
    findings, dropped, cited_raw, saw_image = review_findings(
        list(plan.get("rules", [])),
        workspace_of(state, ctx),
        screenshot,
        {
            "run_id": state["run_id"],
            "spec": state.get("spec", {}),
            "build": builds[-1] if builds else {},
            "checks": latest_checks,
            "round": at.round,
            "models": _models(ctx, state["run_id"]),
            "target": plan_target(state),
        },
        overridden,
        at.sink,
        ctx.plugs.reviewer,
    )
    # A finding citing an overridden rule is counted apart, not as a bad citation (ADR-006).
    over_ids = {str(o.get("rule_id")) for o in overridden}
    entry: dict[str, Any] = {
        "round": at.round,
        "findings": findings,
        "dropped": dropped,
        "overridden": sum(1 for i in cited_raw if i in over_ids),
    }
    if screenshot is not None or image_refused:
        entry["image"] = saw_image
    reviews = [*state.get("reviews", []), entry]
    # Dropped findings never cause a fix round.
    needs_fix = bool(findings) or not latest_checks.get("passed", True)
    goto = "build" if needs_fix and at.round < MAX_FIX_ROUNDS else "approve_result"
    return {"reviews": reviews}, goto


def learn(state: RunState, ctx: Ctx, at: Attempt | None = None) -> Step:
    """A correction becomes a proposed rule (ADR-003 section 6). A rule this run already
    wrote is reused with no learner call (hard rule 5)."""
    at = at or _default_attempt("learn", state, ctx)
    decision = state.get("result_decision", {})
    run_id = state["run_id"]
    correction = str(decision.get("correction") or "")
    reason = str(decision.get("reason") or "")
    rule = ctx.rulebook.for_run(run_id)
    if rule is None:
        draft = ctx.plugs.learner.learn(
            LearnRequest(
                run_id=run_id,
                spec=state.get("spec", {}),
                correction=correction,
                reason=reason,
                models=_models(ctx, state["run_id"]),
                sink=at.sink,
            )
        )
        # The stored rule is built by `rulebook.proposed_from` (hard rule 8): status
        # `proposed`, a `learned-NNN` id, the user's reason.
        rule = ctx.rulebook.propose(draft, run_id=run_id, correction=correction, reason=reason)
    else:
        ctx.rulebook.ensure_logged(rule)  # a resumed learn: no second call, no second rule
    ctx.record.append_event(
        run_id,
        "rule_proposed",
        "learn",
        {"rule_id": rule.id},
        dedupe_key=f"{run_id}:rule_proposed",
    )
    return {"proposed_rule": rulebook.rule_json(rule)}, "deliver"


def git(ws: Path, *args: str) -> subprocess.CompletedProcess[str]:
    """One git command in `ws`, with the factory's identity and `GIT_SAFE` (no signing, no
    hooks), the child environment and a timeout."""
    return subprocess.run(
        ["git", *GIT_IDENTITY, *GIT_SAFE, *args],
        cwd=ws,
        env=config.child_env(),
        capture_output=True,
        text=True,
        timeout=60,
        check=False,
    )


def clean_request(text: str, limit: int = 60) -> str:
    """A request for a commit message (hard rule 6: the text is data): control and format
    characters removed, whitespace collapsed, cut to `limit` characters."""
    kept = "".join(ch for ch in text if ch.isspace() or unicodedata.category(ch)[0] != "C")
    return " ".join(kept.split())[:limit]


def deliver_message(state: RunState) -> str:
    """`App Factory run <run_id>`; a follow-up's: `App Factory run <run_id> (<kind>):
    <request>`, the request cleaned (ADR-013 section 2)."""
    run_id = state["run_id"]
    kind = state.get("kind")
    if not state.get("app_head") or kind not in ("feature", "fix"):
        return f"App Factory run {run_id}"
    return f"App Factory run {run_id} ({kind}): {clean_request(str(state.get('idea', '')))}"


def _own_commit(ws: Path, run_id: str) -> bool:
    """True when HEAD's message is the run's own deliver message (`App Factory run
    <run_id>`, alone or followed by a space)."""
    out = git(ws, "log", "-1", "--format=%s", "HEAD")
    if out.returncode != 0:
        return False
    prefix = f"App Factory run {run_id}"
    subject = out.stdout.strip()
    return subject == prefix or subject.startswith(prefix + " ")


def new_spec_text(state: RunState) -> str:
    """The spec text of the app's `new` run (ADR-022 section 1): a new run's own `spec`; a
    follow-up's frozen `new_spec_text`. A follow-up created before M19 has none and falls
    back to its `app_spec`, the spec of the run it was built on: right when that run was
    the `new` one, but after two or more such follow-ups in a row it is an earlier
    change's spec. The record keeps no spec text, so nothing better can be found (M19
    review item 4)."""
    if state.get("app_head"):
        text = state.get("new_spec_text")
        if text is None:
            text = (state.get("app_spec") or {}).get("text", "")
        return str(text or "")
    return str((state.get("spec") or {}).get("text", ""))


def readme_facts(state: RunState, ctx: Ctx) -> readme.Facts:
    """What the app's README is made of (ADR-022 section 1), from the run's state and the
    record, never the clock: the app's title (`record.app`), the spec text of the app's
    `new` run (a new run's own `spec`; a follow-up's frozen `new_spec_text`, or for one
    created before M19 its `app_spec`), the target, `plan_criteria` and the last checks,
    the last build's assumptions, the run's `created_at` date, and a follow-up's kind and
    request."""
    run_id = state["run_id"]
    spec = state.get("spec") or {}
    title = str(spec.get("title", ""))
    summary = ctx.record.run(run_id)
    if summary is not None and summary.app_id:
        app = ctx.record.app(summary.app_id)
        if app is not None and app.get("title"):
            title = str(app["title"])
    checks_ = state.get("checks") or []
    builds = state.get("builds") or []
    kind = summary.kind if summary is not None else str(state.get("kind") or "new")
    request = summary.request if summary is not None and summary.request else ""
    return readme.Facts(
        run_id=run_id,
        title=title,
        spec_text=new_spec_text(state),
        target=plan_target(state),
        criteria=plan_criteria(state),
        last_checks=dict(checks_[-1]) if checks_ else None,
        assumptions=[str(a) for a in (builds[-1].get("assumptions") or [])] if builds else [],
        date=summary.created_at.date().isoformat() if summary is not None else "",
        kind=kind,
        request=str(request or state.get("idea", "")) if kind in ("feature", "fix") else "",
    )


def deliver(state: RunState, ctx: Ctx, at: Attempt | None = None) -> Step:
    """The workspace becomes a git repository whose HEAD holds every file in it: a commit
    when there is no HEAD yet or the working tree has changes (`git status --porcelain`).
    Idempotent: with no changes, no new commit. Never pushes, never calls the publisher.

    A follow-up (ADR-013 section 2) commits on top of the app's head, always once: also
    with no changes while HEAD is still the app's head. When HEAD is already the run's own
    commit (its message starts with `App Factory run <run_id>`) and the tree is clean, a
    resumed deliver makes no second one. Any other HEAD (a commit made by hand) stops the
    run with `WORKSPACE_CHANGED` and nothing in the folder changes.

    The app's `README.md` (ADR-022 section 1) is written after that check, and only when
    HEAD is not already the run's own commit; `git status` runs after it, so the README is
    part of the commit. It holds no clock, so a resumed deliver writes the same bytes."""
    ws = workspace_of(state, ctx)
    if not (ws / ".git").exists() and git(ws, "init", "-q").returncode != 0:
        raise EngineError("git init failed")
    now = git(ws, "rev-parse", "--verify", "-q", "HEAD")
    has_head = now.returncode == 0
    status = git(ws, "status", "--porcelain")
    if status.returncode != 0:
        raise EngineError("git status failed")
    app_head = state.get("app_head")
    still_at_head = bool(app_head) and now.stdout.strip() == app_head
    moved = bool(app_head) and not still_at_head
    own = has_head and _own_commit(ws, state["run_id"])
    if moved and (status.stdout.strip() or not own):
        return {"stop_reason": WORKSPACE_CHANGED}, "stopped"
    if not own:
        readme.write(ws, readme.text(readme_facts(state, ctx)))
        status = git(ws, "status", "--porcelain")
        if status.returncode != 0:
            raise EngineError("git status failed")
    if not has_head or status.stdout.strip() or still_at_head:
        if git(ws, "add", "-A").returncode != 0:
            raise EngineError("git add failed")
        message = deliver_message(state)
        if git(ws, "commit", "-q", "--allow-empty", "-m", message).returncode:
            raise EngineError("git commit failed")
    head = git(ws, "rev-parse", "HEAD")
    if head.returncode != 0:
        raise EngineError("git rev-parse failed")
    return {"delivered": {"workspace": str(ws), "commit": head.stdout.strip()}}, END


STAGES: dict[str, Callable[[RunState, Ctx, Attempt], Step]] = {
    "intake": intake,
    "shape": shape,
    "layouts": layouts,
    "plan": plan,
    "criteria_tests": criteria_tests,
    "build": build,
    "checks": checks,
    "icon": icon,
    "review": review,
    "learn": learn,
    "deliver": deliver,
}


# --- the approval nodes ---


def _answer_context() -> tuple[str, str | None]:
    """Who answered and the interrupt id, as the runner passed them in the run config."""
    conf = get_config().get("configurable", {})
    return str(conf.get("answered_by") or "unknown"), conf.get("interrupt_id")


def _record_answer(
    ctx: Ctx, run_id: str, stage: str, kind: str, decision: str, by: str, iid: str | None
) -> None:
    """The approval, its event (deduped by interrupt id and decision) and the node's stage
    row, once per decision: a re-answer with another decision after a kill inside the node
    replaces the approval row and gets its own event."""
    ctx.record.record_approval(run_id, kind, decision, by, iid)
    seq = ctx.record.append_event(
        run_id,
        "approval_given",
        stage,
        {"kind": kind, "decision": decision, "by": by},
        dedupe_key=f"{run_id}:{kind}:given:{iid}:{decision}" if iid else None,
    )
    if seq is None:
        return  # this answer was recorded by an earlier run of the node
    attempt = _begin(ctx, run_id, stage, 0)
    _finish(ctx, run_id, stage, 0, attempt, "ok", time.monotonic())


def shown_layouts(state: RunState) -> list[dict[str, Any]]:
    """The layouts as the approval shows them: each re-parsed, with its SVG."""
    out: list[dict[str, Any]] = []
    for raw in state.get("layouts") or []:
        layout = wireframe.parse(raw)
        if layout is not None:
            out.append({**layout.model_dump(), "svg": wireframe.svg(layout)})
    return out


def spec_payload(state: RunState) -> dict[str, Any]:
    spec = state.get("spec", {})
    shown = {
        **spec,
        "overrides": list(spec.get("overrides") or []),
        "criteria": list(spec.get("criteria") or []),
        "criteria_dropped": list(spec.get("criteria_dropped") or []),
        "overview": spec.get("overview"),  # None for a run shaped before M22 (ADR-025)
    }
    return {
        "kind": "spec",
        "spec": shown,
        "questions": list(spec.get("questions", [])),
        "layouts": shown_layouts(state),
        "adjusts_left": max(0, wireframe.ADJUSTS_MAX - int(state.get("adjusts") or 0)),
    }


def builder_choice(state: RunState, settings: Settings) -> dict[str, Any]:
    """The spec approval's builder choice (ADR-017 section 2.2), merged into the payload by
    `approve_spec`: `builders` (name, label, `available`, `warning`; `why` when the built-in
    one is not offered) and `builder_default`, for the spec's target (ADR-019 section 2.1):
    an outside builder is available when its program is found now; `native` on
    `web-small` only."""
    offered = outside_builder.choices(settings, spec_target(state))
    return {"builders": offered, "builder_default": outside_builder.default_of(settings, offered)}


def _interrupt_key() -> str | None:
    """A key for the approval node's pending interrupt: its task's checkpoint namespace,
    the same when the node runs again on the answer (LangGraph's interrupt id is made from
    it). None outside a graph run."""
    try:
        ns = get_config().get("configurable", {}).get("checkpoint_ns")
    except RuntimeError:
        return None
    return str(ns) if ns else None


READY_CACHE_MAX = 64


def _missing(ctx: Ctx) -> list[str]:
    """The Flutter kit's missing items, asked once per approval interrupt (ADR-019 section
    2.1): a node that runs again for the same interrupt reuses the answer."""
    key = _interrupt_key()
    if key is not None and key in ctx.ready_cache:
        return list(ctx.ready_cache[key])
    missing = [str(m) for m in ctx.plugs.flutter.ready(ctx.settings)]
    if key is not None:
        if len(ctx.ready_cache) >= READY_CACHE_MAX:
            ctx.ready_cache.pop(next(iter(ctx.ready_cache)))
        ctx.ready_cache[key] = missing
    return list(missing)


def target_choice(state: RunState, ctx: Ctx) -> dict[str, Any]:
    """The spec approval's target (ADR-019 section 2.1), merged into the payload by
    `approve_spec`: `target` (what the spec was shaped for) and `targets` (each with name,
    label, `available`, `missing` and the phone's `FLUTTER_WARNING`)."""
    return {"target": spec_target(state), "targets": targets_of(_missing(ctx))}


def targets_of(missing: list[str]) -> list[dict[str, Any]]:
    """The spec approval's `targets` list for the Flutter kit's `missing` items."""
    return [
        {
            "name": WEB,
            "label": TARGET_LABELS[WEB],
            "available": True,
            "missing": [],
            "warning": None,
        },
        {
            "name": FLUTTER,
            "label": TARGET_LABELS[FLUTTER],
            "available": not missing,
            "missing": missing,
            "warning": FLUTTER_WARNING,
        },
    ]


def rechecked_options(target: str, ctx: Ctx) -> dict[str, Any]:
    """Review F3: the pending spec approval's `targets`, `builders` and `builder_default`,
    asked again now (the Flutter kit's `ready` and each outside builder's program) for the
    payload's shaped `target`; `Engine.recheck` lays them over the saved payload."""
    offered = outside_builder.choices(ctx.settings, target)
    return {
        "targets": targets_of([str(m) for m in ctx.plugs.flutter.ready(ctx.settings)]),
        "builders": offered,
        "builder_default": outside_builder.default_of(ctx.settings, offered),
    }


def _picked(state: RunState, ctx: Ctx, answer: SpecAnswer, iid: str | None) -> Any:
    """On approve with a layout: the layout re-parsed, `wireframe.svg` written to the run's
    artifacts and `layout_picked` recorded (deduped by interrupt id). Else None."""
    if answer.decision != "approve" or not answer.layout:
        return None
    raw = next((x for x in state.get("layouts") or [] if x.get("name") == answer.layout), None)
    layout = wireframe.parse(raw)
    if layout is None:
        return None
    run_id = state["run_id"]
    artifacts = ctx.settings.artifacts_dir / run_id
    artifacts.mkdir(parents=True, exist_ok=True)
    (artifacts / "wireframe.svg").write_text(wireframe.svg(layout), encoding="utf-8")
    ctx.record.append_event(
        run_id,
        "layout_picked",
        "approve_spec",
        {
            "name": layout.name,
            "origin_rank": layout.origin_rank,
            "adjusted": layout.adjusted,
            "adjusts": int(state.get("adjusts") or 0),
        },
        dedupe_key=f"{run_id}:layout_picked:{iid}" if iid else None,
    )
    return layout.model_dump()


def approve_spec(state: RunState, ctx: Ctx) -> Command[str]:
    answer = interrupt(
        {
            **spec_payload(state),
            **builder_choice(state, ctx.settings),
            **target_choice(state, ctx),
        },
        response_schema=SpecAnswer,
    )
    by, iid = _answer_context()
    _record_answer(ctx, state["run_id"], "approve_spec", "spec", answer.decision, by, iid)
    if answer.decision == "adjust":
        # ADR-014 section 3: no approval, no edited text; back to `layouts`.
        request = {"layout": answer.layout, "instruction": answer.adjust}
        return Command(goto="layouts", update={"adjust_request": request})
    # The resolved records of the accepted ids (the runner checked them against the
    # payload); none on reject.
    keep = set(answer.overrides or []) if answer.decision == "approve" else set()
    proposed = list(state.get("spec", {}).get("overrides") or [])
    accepted = [o for o in proposed if o.get("rule_id") in keep]
    # Criteria the person kept, as full records (ADR-009 section 2); none on reject.
    keep_c = set(answer.criteria or []) if answer.decision == "approve" else set()
    kept = [c for c in state.get("spec", {}).get("criteria") or [] if c.get("id") in keep_c]
    approval = {
        **answer.model_dump(),
        "overrides": accepted,
        "criteria": kept,
        "by": by,
        "wireframe": _picked(state, ctx, answer, iid),
    }
    if answer.decision == "approve":
        # ADR-017 section 2.3: who builds, and the warning the person was shown.
        name = answer.builder or "native"
        approval["builder"] = name
        approval["builder_warning"] = (
            outside_builder.WARNING if name in outside_builder.OUTSIDE else None
        )
        ctx.record.append_event(
            state["run_id"],
            "builder_chosen",
            "approve_spec",
            {"builder": name, "warning": name in outside_builder.OUTSIDE},
            dedupe_key=f"{state['run_id']}:builder_chosen:{iid}" if iid else None,
        )
        # ADR-019 section 2.2: the shaped target (the runner refused any other)
        target = answer.target or spec_target(state)
        approval["target"] = target
        ctx.record.append_event(
            state["run_id"],
            "target_chosen",
            "approve_spec",
            {"target": target},
            dedupe_key=f"{state['run_id']}:target_chosen:{iid}" if iid else None,
        )
    update: dict[str, Any] = {"spec_approval": approval}
    if answer.edited_text:
        update["spec"] = {**state.get("spec", {}), "text": answer.edited_text}
    if answer.decision == "reject":
        return Command(goto="stopped", update={**update, "stop_reason": "spec-rejected"})
    return Command(goto="plan", update=update)


def result_payload(state: RunState, ctx: Ctx) -> dict[str, Any]:
    builds = state.get("builds", [])
    latest = builds[-1] if builds else {}
    all_checks = state.get("checks", [])
    reviews = state.get("reviews", [])
    usage = ctx.record.usage(state["run_id"])
    return {
        "kind": "result",
        "build": latest,
        "checks": all_checks[-1] if all_checks else None,
        "findings": reviews[-1]["findings"] if reviews else [],
        "dropped": int(reviews[-1].get("dropped", 0)) if reviews else 0,
        "overridden": list(state.get("plan", {}).get("overridden") or []),
        "criteria": plan_criteria(state),
        "assumptions": list(latest.get("assumptions", [])),
        "cost": {"known_usd": usage.cost_known_usd, "unknown_calls": usage.unknown_calls},
        "precedents": built_on(state),
        # Review F5: the run-wide count, so a restore in an earlier round still shows
        # ("restored N times", ADR-019 section 12); the latest build and checks miss it.
        "protected_changes": protected_changes(state),
        # ADR-021 section 4: the icon, its model and cost, or the line why there is none
        "icon": icons.shown(icon_of(state, ctx)),
    }


def approve_result(state: RunState, ctx: Ctx) -> Command[str]:
    answer = interrupt(result_payload(state, ctx), response_schema=ResultAnswer)
    by, iid = _answer_context()
    _record_answer(ctx, state["run_id"], "approve_result", "result", answer.decision, by, iid)
    update = {"result_decision": {**answer.model_dump(), "by": by}}
    return Command(goto="learn" if answer.decision == "correct" else "deliver", update=update)


def stopped(state: RunState) -> dict[str, Any]:
    """The end of a stopped run; `stop_reason` is already in the state. The runner records
    it (status, `run_stopped`, `run_finished`) after `invoke` returns."""
    return {}
