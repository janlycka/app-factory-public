"""Shared types of the engine (ADR-002). Written by the planner before M1's builders start;
a change here is a contract change: ask the planner.
"""

from datetime import datetime
from typing import Any, Literal, Protocol

from pydantic import BaseModel, ConfigDict

ModelSlot = Literal["light", "heavy", "builder"]
"""Which configured model a role uses (live provider, M2). Scripted ids ignore it."""

RunStatus = Literal["running", "waiting", "stopped", "delivered", "interrupted", "discarded"]
"""M60 B1: `discarded` is a stopped, interrupted or waiting run the person deleted: kept on
disk with its record and trace, off the line, `GET /runs` and the counts."""
RunKind = Literal["new", "feature", "fix"]
"""A run that makes a new app, or a follow-up on one (ADR-013 section 2)."""
AppState = Literal["building", "delivered", "stopped"]
"""Derived, never stored (ADR-013 section 1)."""
StageOutcome = Literal["ok", "failed", "killed", "capped"]
ApprovalKind = Literal["spec", "result", "publish", "install", "mark_done"]
"""`mark_done`: mark the idea done in the ideas repo after delivery (ADR-033)."""
CallOutcome = Literal["ok", "deadline", "error", "pending"]
"""A pending call has a cost reservation and no final booking yet."""
CostStatus = Literal["reported", "estimate", "unknown", "scripted", "local"]
"""`local`: a call to a custom server on a local host, $0 known (ADR-004 10.3, 10.13)."""
ServerKind = Literal["scripted", "openrouter", "custom", "anthropic", "openai", "outside"]
"""Which server a call went to (`model_calls.server`, schema 4; ADR-004 10.3). `outside`: a
call an outside builder reported (ADR-017 section 6.2); the engine never made it."""
EventType = Literal[
    "run_started",
    "stage_started",
    "stage_finished",
    "waiting_for_approval",
    "approval_given",
    "model_call",
    "run_resumed",
    "run_stopped",
    "run_finished",
    "run_interrupted",
    "rule_proposed",
    "tool_call",
    "idea_received",
    "build_progress",
    "guard_stop",
    "done_refused",
    "app_changed",
    "layout_picked",
    "layouts_failed",
    "overview_failed",
    "precedents_keyword_only",
    "builder_chosen",
    "autostart_refused",
    "target_chosen",
    "caps_for_target",
    "criteria_tests_written",
    "criteria_tests_restored",
    "install",
    "icon",
    "pitch",
    "mark_done",
    "run_discarded",
    "caps_raised",
]
EVENT_TYPES: tuple[EventType, ...] = (
    "run_started",
    "stage_started",
    "stage_finished",
    "waiting_for_approval",
    "approval_given",
    "model_call",
    "run_resumed",
    "run_stopped",
    "run_finished",
    "run_interrupted",
    "rule_proposed",
    "tool_call",
    "idea_received",
    "build_progress",
    "guard_stop",
    "done_refused",
    "app_changed",
    "layout_picked",
    "layouts_failed",
    "overview_failed",
    "precedents_keyword_only",
    "builder_chosen",
    "autostart_refused",
    "target_chosen",
    "caps_for_target",
    "criteria_tests_written",
    "criteria_tests_restored",
    "install",
    "icon",
    "pitch",
    "mark_done",
    "run_discarded",
    "caps_raised",
)


class _Frozen(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")


class ModelCallRecord(_Frozen):
    """One model call, as booked by `models.invoke_*` into a `CallSink` (ADR-002 section 7).

    `cost_usd` is None when the cost is unknown, never 0 for an unknown cost (hard rule 7).
    `error` is an exception class name only, never its text."""

    role: str
    model_id: str
    at: datetime
    duration_ms: int
    outcome: CallOutcome
    input_tokens: int | None = None
    output_tokens: int | None = None
    cost_usd: float | None = None
    cost_status: CostStatus
    error: str | None = None
    server: ServerKind = "scripted"


class CallSink(Protocol):
    """Where the model entry point checks the budget and books each call (ADR-002 section 7).
    `Record.sink(...)` gives one per stage attempt; tests may use their own."""

    def budget(self) -> str | None:
        """A cap reason (`cap:cost`, `cap:time`) if no further call may be made, else None."""
        ...

    def book(self, call: ModelCallRecord) -> None:
        """Write the call to `model_calls` and append a `model_call` event."""
        ...


class RunUsage(_Frozen):
    """What a run has used so far, from the run record (ADR-002 section 5)."""

    steps: int = 0
    seconds: float = 0.0
    cost_known_usd: float = 0.0
    unknown_calls: int = 0
    failed_attempts: dict[str, int] = {}
    """Keyed `"<stage>:<round>"`."""


class Event(_Frozen):
    """One row of the event record = one SSE event (ADR-002 section 5). No content in `data`."""

    seq: int
    run_id: str
    at: datetime
    type: EventType
    stage: str | None = None
    data: dict[str, Any] = {}


class RunSummary(_Frozen):
    run_id: str
    created_at: datetime
    updated_at: datetime
    status: RunStatus
    stop_reason: str | None = None
    current_stage: str | None = None
    cost_known_usd: float = 0.0
    unknown_calls: int = 0
    source: dict[str, Any] = {"kind": "typed"}
    """Where the run's idea came from (ADR-007 section 4): `{"kind": "typed"}` or
    `{"kind": "phone", "idea_id", "title"}`."""
    app_id: str | None = None
    """The app the run belongs to (ADR-013 section 1)."""
    kind: RunKind = "new"
    idea: str | None = None
    """`runs.idea` (data, hard rule 6): the idea, or a follow-up's request."""
    request: str | None = None
    """A follow-up's request (data, hard rule 6); None for a `new` run."""


class StageRow(_Frozen):
    stage: str
    round: int
    attempt: int
    started_at: datetime
    ended_at: datetime | None = None
    outcome: StageOutcome | None = None
    error: str | None = None
    duration_ms: int | None = None
    cost_usd: float = 0.0
    unknown_calls: int = 0
    summary: str | None = None
    """What a build step did, in plain words (M29 D1, `step_summary`): on the last attempt
    of each build round with a record; None elsewhere and in older runs. Data (rule 6)."""


class RunView(_Frozen):
    """A run for a client: summary, stages, and the pending approval's payload, if any."""

    summary: RunSummary
    stages: list[StageRow] = []
    waiting_for: Literal["spec", "result"] | None = None
    pending: dict[str, Any] | None = None
    progress: dict[str, int] | None = None
    """The latest probed build step (ADR-009 section 7): `passed`, `total`, `round`,
    `step`; None before the first probe."""


class GraphNode(_Frozen):
    id: str
    label: str
    kind: Literal["stage", "approval", "end"]


class GraphEdge(_Frozen):
    model_config = ConfigDict(frozen=True, extra="forbid", populate_by_name=True)

    source: str
    target: str
    label: str | None = None
    kind: Literal["flow", "retry", "stop"] = "flow"


class GraphDescription(_Frozen):
    nodes: list[GraphNode]
    edges: list[GraphEdge]
    mermaid: str


class EngineApi(Protocol):
    """What the local API needs from the engine (`runner.Engine` implements it; T4 tests
    against a fake). Errors: `RunNotFoundError`, `RunNotWaitingError`, `RunBusyError`,
    `InvalidAnswerError` from `app_factory.errors`."""

    def start_background(self, idea: str, *, source: str = "typed") -> str:
        """Create the run and return its id at once; the run proceeds in a background thread."""
        ...

    def answer_background(
        self, run_id: str, kind: Literal["spec", "result"], answer: dict[str, Any], by: str
    ) -> None:
        """Validate synchronously (raise on a wrong kind, a busy run or an invalid answer),
        then resume in a background thread."""
        ...

    def resume_background(
        self,
        run_id: str,
        *,
        raise_cap: bool = False,
        cap: str | None = None,
        stage_rows: int | None = None,
    ) -> None:
        """Resume a held run, or (M60 B1) a stopped one from the stage that stopped it;
        `raise_cap` first raises the cap that stopped it, which `cap` must name (and
        `stage_rows`, when given, the run's count of stage rows: the stop the person saw).
        `RunNotResumableError` when it cannot be resumed."""
        ...

    def discard(self, run_id: str) -> RunView:
        """M60 B1: a stopped, interrupted or waiting run becomes `discarded` (nothing is
        erased). `RunBusyError` for a running run, `RunNotResumableError` otherwise."""
        ...

    def recheck(self, run_id: str) -> RunView:
        """Ask the Flutter kit and the outside builders again for the pending spec
        approval and return the view with its refreshed `targets` and `builders` (review
        F3). `RunNotWaitingError` when no spec approval is pending."""
        ...

    def view(self, run_id: str) -> RunView: ...

    def runs(self) -> list[RunSummary]: ...

    # --- apps (ADR-013 section 5). Errors: `AppNotFoundError` (404),
    # `FollowUpRefusedError` (409, its `reason`) from `app_factory.errors`.

    def search_apps(self, q: str | None) -> dict[str, Any]:
        """Search (M26): `{"mode": "hybrid"|"keyword", "ids": [app id, ...]}` best first;
        an empty query gives every app in `apps()`'s order."""
        ...

    def apps(self) -> list[dict[str, Any]]:
        """Every app, newest `updated_at` first: `app_id`, `title`, `state`, `runs`,
        `waiting`, `last_cost_usd`, `unknown_calls`, `updated_at`."""
        ...

    def app(self, app_id: str) -> dict[str, Any]:
        """One app: `app_id`, `title`, `state`, `head`, `runs` (`RunSummary` as JSON, newest
        first), `waiting` [`request_id`, `kind`, `title`, `reported_on`]."""
        ...

    def start_follow_up(
        self,
        app_id: str,
        request: str,
        kind: str,
        *,
        source: dict[str, Any] | None = None,
        background: bool = False,
    ) -> str:
        """Create a follow-up run on the app (refused as a whole, nothing created, with a
        reason) and run it, in a background thread when `background`. Returns its id."""
        ...

    def start_request(
        self, app_id: str, request_id: int, *, by: str = "person", background: bool = True
    ) -> str:
        """Start a waiting request from the phone as a follow-up of the app (refused like
        `start_follow_up`, or with "request already started"; `RequestNotFoundError` (404)
        when the app has no such request). Returns the run's id."""
        ...

    # --- rules (ADR-003 section 7). Errors: `RuleNotFoundError`, `RuleStateError`,
    # `InvalidRuleError` from `app_factory.errors`.

    def rules(self, status: str | None = None) -> list[dict[str, Any]]:
        """Every rule (or those with `status`) as JSON plus `group`; proposed ones also
        carry `nearest` [`id`, `principle`, `status`]."""
        ...

    def search_rules(self, q: str | None, status: str | None = None) -> dict[str, Any]:
        """Search (M26): `{"mode": "hybrid"|"keyword", "ids": [rule id, ...]}` best
        first, only of `status` when given; an empty query gives every rule in order."""
        ...

    def rule(self, rule_id: str) -> dict[str, Any]:
        """One rule as JSON plus `group`, `history` [`at`, `status`, `decision`, `by`,
        `reason`] and `nearest`."""
        ...

    def decide_rule(
        self,
        rule_id: str,
        decision: str,
        *,
        by: str,
        reason: str | None = None,
        fields: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        """A human's decision (approve, edit, reject, retire); the rule after it."""
        ...

    def create_rule(self, fields: dict[str, Any], *, by: str) -> dict[str, Any]:
        """M37 B3: a rule a person wrote, stored `proposed` with `source: hand` under an id
        the engine makes (`hand-NNN`); only the form's fields are read. The rule as
        `rule()` gives it. `InvalidRuleError` names the fields at fault."""
        ...

    def rule_problems(self) -> int:
        """How many rule files are not used (they do not parse or validate)."""
        ...

    # --- the model server (ADR-004 section 5; 10.5, 10.10). Errors: `SettingsError`,
    # `ScriptedModeError`, `TooSoonError` from `app_factory.errors`. No answer holds a key.

    def server_info(self) -> dict[str, Any]:
        """`server` (`scripted`, `openrouter`, `custom`, `anthropic`, `openai`) and `local`,
        for `GET /info`."""
        ...

    def model_settings(self) -> dict[str, Any]:
        """`mode`, `server`, `base_url`, `builder_model`, `light_model`, `local`,
        `key_present`, `source` (`settings` or `env`)."""
        ...

    def put_model_settings(self, values: dict[str, Any]) -> dict[str, Any]:
        """Validate and store all four fields; the new `model_settings()`."""
        ...

    def delete_model_settings(self) -> dict[str, Any]:
        """Remove the stored settings (back to `.env`); the new `model_settings()`."""
        ...

    def test_model_settings(self) -> dict[str, Any]:
        """One tiny call: `ok`, `model_id`, `duration_ms`, `error` (a class name or None)."""
        ...

    # --- ADR-018: the trace, a model per stage, the trust number. Read-only but
    # `put_stage_models`; `RunNotFoundError` (404), `SettingsError` (422).

    def trace(self, run_id: str) -> dict[str, Any]:
        """`run_id`, `items` [`kind`, `start`, `stage`, `round`, `attempt`, `what`, `model`,
        `server`, `input_tokens`, `output_tokens`, `duration_ms`, `cost_usd`, `cost_status`,
        `outcome`, `error`], `totals` and `truncated` (ADR-018 section 1.3)."""
        ...

    def stage_models(self) -> dict[str, Any]:
        """`stages` {stage: tier}, `models` {stage: {tier: model id}}, `source`
        (`default` or `settings`; ADR-018 section 3.4)."""
        ...

    def put_stage_models(self, tiers: dict[str, Any]) -> dict[str, Any]:
        """Validate and store the four tiers; the new `stage_models()`."""
        ...

    def trust(self) -> dict[str, Any]:
        """`min_runs` and `kinds` (ADR-018 section 4.3)."""
        ...
