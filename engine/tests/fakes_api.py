"""Fakes for the local API's tests: an `EngineApi` and an event source, no engine or record."""

from __future__ import annotations

import json
import threading
from collections.abc import Callable
from datetime import UTC, datetime
from typing import Any, Literal

from app_factory import api, errors, types

TOKEN = "test-token-123"
AUTH = {"Authorization": f"Bearer {TOKEN}"}
AT = datetime(2026, 12, 4, 23, 10, 5, tzinfo=UTC)
APP_DELIVERED = "a-20261204-0a0b0c"
APP_BUILDING = "a-20261204-0d0e0f"
REQUEST_WAITING = 7
"""The one request the fake engine knows (on either app)."""

GRAPH = types.GraphDescription(
    nodes=[
        types.GraphNode(id="shape", label="Shape", kind="stage"),
        types.GraphNode(id="approve_spec", label="Approve spec", kind="approval"),
        types.GraphNode(id="stopped", label="Stopped", kind="end"),
    ],
    edges=[
        types.GraphEdge(source="shape", target="approve_spec"),
        types.GraphEdge(source="approve_spec", target="stopped", label="reject", kind="stop"),
    ],
    mermaid="graph TD\n  shape --> approve_spec",
)


def summary(run_id: str, status: types.RunStatus = "waiting") -> types.RunSummary:
    return types.RunSummary(
        run_id=run_id, created_at=AT, updated_at=AT, status=status, current_stage="shape"
    )


class FakeEngine:
    """Records calls. Runs it knows: `r-wait-spec` (waits on spec), `r-busy`, `r-done`.
    Rules it knows: `demo-001` (approved), `learned-001` (proposed). Apps it knows:
    `APP_DELIVERED`, `APP_BUILDING` (a follow-up there is refused as busy)."""

    def __init__(self) -> None:
        self.started: list[tuple[str, str]] = []
        self.answers: list[tuple[str, str, dict[str, Any], str]] = []
        self.resumed: list[str] = []
        self.rechecked: list[str] = []
        self.known = {"r-wait-spec", "r-busy", "r-done"}
        self.rulebook: dict[str, dict[str, Any]] = {
            "demo-001": fake_rule("demo-001", "approved", "stack"),
            "learned-001": fake_rule("learned-001", "proposed"),
        }
        self.decisions: list[tuple[str, str, str, str | None, dict[str, Any] | None]] = []
        self.problems = 0
        self.app_states: dict[str, str] = {
            APP_DELIVERED: "delivered",
            APP_BUILDING: "building",
        }
        self.follow_ups: list[tuple[str, str, str, bool]] = []
        self.requests_started: list[tuple[str, int, str, bool]] = []

    def _known(self, run_id: str) -> None:
        if run_id not in self.known:
            raise errors.RunNotFoundError(f"run {run_id}")

    def start_background(self, idea: str, *, source: str = "typed") -> str:
        self.started.append((idea, source))
        return f"r-new-{len(self.started)}"

    def answer_background(
        self, run_id: str, kind: Literal["spec", "result"], answer: dict[str, Any], by: str
    ) -> None:
        self._known(run_id)
        if run_id == "r-busy":
            raise errors.RunBusyError(run_id)
        if run_id == "r-done" or kind != "spec":
            raise errors.RunNotWaitingError(run_id)
        if answer.get("decision") not in ("approve", "reject"):
            raise errors.InvalidAnswerError(["decision"])
        self.answers.append((run_id, kind, answer, by))

    def resume_background(
        self,
        run_id: str,
        *,
        raise_cap: bool = False,
        cap: str | None = None,
        stage_rows: int | None = None,
    ) -> None:
        self._known(run_id)
        if run_id == "r-busy":
            raise errors.RunBusyError(run_id)
        if run_id == "r-done":
            raise errors.RunNotWaitingError(run_id)
        self.resumed.append(run_id)

    def discard(self, run_id: str) -> types.RunView:
        self._known(run_id)
        if run_id == "r-busy":
            raise errors.RunBusyError(run_id)
        return self.view(run_id)

    def recheck(self, run_id: str) -> types.RunView:
        self._known(run_id)
        if run_id == "r-busy":
            raise errors.RunBusyError(run_id)
        if run_id == "r-done":
            raise errors.RunNotWaitingError(run_id)
        self.rechecked.append(run_id)
        return self.view(run_id)

    def view(self, run_id: str) -> types.RunView:
        self._known(run_id)
        return types.RunView(
            summary=summary(run_id),
            waiting_for="spec",
            pending={"kind": "spec", "questions": ["Who uses it?"]},
        )

    def runs(self) -> list[types.RunSummary]:
        return [summary(r) for r in sorted(self.known)]

    # --- apps (ADR-013 section 5) ---

    def apps(self) -> list[dict[str, Any]]:
        return [
            {
                "app_id": app_id,
                "title": f"App {app_id}",
                "state": state,
                "runs": 1,
                "waiting": 0,
                "last_cost_usd": 0.0,
                "unknown_calls": 0,
                "updated_at": "2026-12-04T23:10:05.123Z",
            }
            for app_id, state in self.app_states.items()
        ]

    def app(self, app_id: str) -> dict[str, Any]:
        if app_id not in self.app_states:
            raise errors.AppNotFoundError(app_id)
        run = summary("r-done", "delivered").model_copy(update={"app_id": app_id})
        return {
            "app_id": app_id,
            "title": f"App {app_id}",
            "state": self.app_states[app_id],
            "head": "0123abc" if self.app_states[app_id] == "delivered" else None,
            "runs": [run.model_dump(mode="json")],
            "waiting": [],
        }

    def start_follow_up(
        self,
        app_id: str,
        request: str,
        kind: str,
        *,
        source: dict[str, Any] | None = None,
        background: bool = False,
    ) -> str:
        if app_id not in self.app_states:
            raise errors.AppNotFoundError(app_id)
        if kind not in ("feature", "fix"):
            raise errors.FollowUpRefusedError("kind must be feature or fix")
        if not request.strip():
            raise errors.FollowUpRefusedError("request is empty")
        if self.app_states[app_id] == "building":
            raise errors.FollowUpRefusedError("app is busy")
        self.follow_ups.append((app_id, request, kind, background))
        return f"r-follow-{len(self.follow_ups)}"

    def start_request(
        self, app_id: str, request_id: int, *, by: str = "person", background: bool = True
    ) -> str:
        if app_id not in self.app_states:
            raise errors.AppNotFoundError(app_id)
        if request_id != REQUEST_WAITING:
            raise errors.RequestNotFoundError(request_id)
        if (app_id, request_id) in [(a, r) for a, r, _, _ in self.requests_started]:
            raise errors.FollowUpRefusedError("request already started")
        if self.app_states[app_id] == "building":
            raise errors.FollowUpRefusedError("app is busy")
        self.requests_started.append((app_id, request_id, by, background))
        return f"r-request-{request_id}"

    # --- search (M26) ---

    def search_apps(self, q: str | None) -> dict[str, Any]:
        ids = [str(a["app_id"]) for a in self.apps()]
        words = (q or "").lower().split()
        if words:
            ids = [a["app_id"] for a in self.apps() if all(w in a["title"].lower() for w in words)]
        return {"mode": "keyword", "ids": ids}

    def search_rules(self, q: str | None, status: str | None = None) -> dict[str, Any]:
        words = (q or "").lower().split()
        ids = [
            str(r["id"])
            for r in self.rules(status)
            if all(w in str(r["principle"]).lower() for w in words)
        ]
        return {"mode": "keyword", "ids": ids}

    # --- rules (ADR-003 section 7; shapes of section 13 item 11) ---

    def rules(self, status: str | None = None) -> list[dict[str, Any]]:
        if status not in (None, "proposed", "approved", "retired"):
            raise errors.InvalidRuleError(["status"])
        out = []
        for r in self.rulebook.values():
            if status is None or r["status"] == status:
                item = dict(r)
                if r["status"] == "proposed":
                    item["nearest"] = [
                        {
                            "id": "demo-001",
                            "principle": "A page says what it is for.",
                            "status": "approved",
                        }
                    ]
                out.append(item)
        return out

    def rule(self, rule_id: str) -> dict[str, Any]:
        if rule_id not in self.rulebook:
            raise errors.RuleNotFoundError("rule not found")
        history = [
            {
                "at": "2026-12-04T23:10:05.123Z",
                "status": "proposed",
                "decision": "propose",
                "by": "learn",
                "reason": "proposed from a correction",
            }
        ]
        return {**self.rulebook[rule_id], "history": history, "nearest": []}

    def decide_rule(
        self,
        rule_id: str,
        decision: str,
        *,
        by: str,
        reason: str | None = None,
        fields: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        moves = {
            "approve": ("proposed", "approved"),
            "edit": ("proposed", "approved"),
            "reject": ("proposed", "retired"),
            "retire": ("approved", "retired"),
        }
        if decision not in moves:
            raise errors.InvalidRuleError(["decision"])
        if rule_id not in self.rulebook:
            raise errors.RuleNotFoundError("rule not found")
        rule = self.rulebook[rule_id]
        if rule["status"] != moves[decision][0]:
            raise errors.RuleStateError("rule state")
        if decision != "approve" and not (reason or "").strip():
            raise errors.InvalidRuleError(["reason"])
        self.decisions.append((rule_id, decision, by, reason, fields))
        rule = {**rule, **(fields or {}), "status": moves[decision][1]}
        self.rulebook[rule_id] = rule
        return dict(rule)

    def create_rule(self, fields: dict[str, Any], *, by: str) -> dict[str, Any]:
        """M37 B3: as the engine, `proposed` and `source: hand` whatever `fields` holds."""
        rule_id = f"hand-{sum(r.startswith('hand-') for r in self.rulebook) + 1:03d}"
        self.rulebook[rule_id] = {
            **fake_rule(rule_id, "proposed", fields.get("scope")),
            "principle": fields.get("principle"),
            "reason": fields.get("reason"),
            "source": {"from": "hand", "date": "2026-12-13", "kind": "recorded", "run_id": None},
        }
        return self.rule(rule_id)

    def rule_problems(self) -> int:
        return self.problems

    # --- the model server (ADR-004 10.10) ---

    def server_info(self) -> dict[str, Any]:
        return {"server": "scripted", "local": False}

    def model_settings(self) -> dict[str, Any]:
        return {
            "mode": "scripted",
            "server": "openrouter",
            "base_url": "https://openrouter.ai/api/v1",
            "builder_model": "anthropic/claude-sonnet-5.5",
            "light_model": "anthropic/claude-haiku-5.5",
            "local": False,
            "key_present": False,
            "source": "env",
        }

    def put_model_settings(self, values: dict[str, Any]) -> dict[str, Any]:
        return {**self.model_settings(), **values, "source": "settings"}

    def delete_model_settings(self) -> dict[str, Any]:
        return self.model_settings()

    def test_model_settings(self) -> dict[str, Any]:
        raise errors.ScriptedModeError("scripted mode")

    # --- ADR-018: the trace, a model per stage, the trust number ---

    def trace(self, run_id: str) -> dict[str, Any]:
        self._known(run_id)
        return {
            "run_id": run_id,
            "items": [
                {
                    "kind": "model",
                    "start": "2026-12-04T23:10:05.123Z",
                    "stage": "shape",
                    "round": 0,
                    "attempt": 1,
                    "what": "shape",
                    "model": "scripted-light",
                    "server": "scripted",
                    "input_tokens": None,
                    "output_tokens": None,
                    "duration_ms": 3,
                    "cost_usd": None,
                    "cost_status": "unknown",
                    "outcome": "ok",
                    "error": None,
                }
            ],
            "totals": {
                "model_calls": 1,
                "tool_calls": 0,
                "input_tokens": 0,
                "output_tokens": 0,
                "tokens_missing": 1,
                "cost": {"known_usd": 0.0, "unknown_calls": 1},
            },
            "truncated": 0,
        }

    stage_tiers: dict[str, str] | None = None

    def stage_models(self) -> dict[str, Any]:
        tiers = self.stage_tiers or {s: "balanced" for s in ("shape", "build", "review", "learn")}
        light, builder = "scripted-light", "scripted-builder"
        asked = {"shape": light, "build": builder, "review": light, "learn": light}
        return {
            "stages": dict(tiers),
            "models": {s: {"cheap": light, "balanced": asked[s], "best": builder} for s in asked},
            "source": "default" if self.stage_tiers is None else "settings",
        }

    def put_stage_models(self, tiers: dict[str, Any]) -> dict[str, Any]:
        self.stage_tiers = {str(k): str(v) for k, v in tiers.items()}
        return self.stage_models()

    def trust(self) -> dict[str, Any]:
        return {"min_runs": 5, "kinds": []}


def fake_rule(rule_id: str, status: str, scope: str | None = "wording") -> dict[str, Any]:
    """A rule as `GET /rules` serves it (ADR-003 section 13 item 11)."""
    return {
        "id": rule_id,
        "principle": "Say what the page is for.",
        "reason": "I could not tell what it did",
        "example": {"run_id": "r-1", "correction": "add a title"},
        "counter_example": None,
        "applies_when": None,
        "scope": scope,
        "group": {"wording": "taste", "stack": "house"}.get(scope or ""),
        "checkable_from": "diff",
        "check": None,
        "priority_note": None,
        "status": status,
        "source": {"from": "run r-1", "date": "2026-12-04", "kind": "recorded", "run_id": "r-1"},
    }


def event(seq: int, run_id: str = "r1", type: types.EventType = "stage_started") -> types.Event:
    return types.Event(
        seq=seq, run_id=run_id, at=AT, type=type, stage="shape", data={"round": 0, "attempt": 1}
    )


class FakeEvents:
    """An append-only event list. `on_call(n)` runs before the n-th `events_after` call
    (1-based), so a test can add events while the stream is polling."""

    def __init__(self, events: list[types.Event] | None = None) -> None:
        self.events: list[types.Event] = list(events or [])
        self.calls: list[tuple[int, str | None, int]] = []
        self.hooks: dict[int, Callable[[], None]] = {}
        self._lock = threading.Lock()

    def append(self, ev: types.Event) -> None:
        with self._lock:
            self.events.append(ev)

    def events_after(
        self, after: int, run_id: str | None = None, limit: int = 500
    ) -> list[types.Event]:
        self.calls.append((after, run_id, limit))
        hook = self.hooks.get(len(self.calls))
        if hook is not None:
            hook()
        with self._lock:
            out = [e for e in self.events if e.seq > after and run_id in (None, e.run_id)]
        return sorted(out, key=lambda e: e.seq)[:limit]


def make_app(
    engine: FakeEngine | None = None, events: FakeEvents | None = None
) -> tuple[Any, FakeEngine, FakeEvents]:
    eng = engine or FakeEngine()
    evs = events or FakeEvents()
    return api.create_app(eng, evs, TOKEN, GRAPH, poll_seconds=0.01), eng, evs


def parse_sse(body: str) -> list[dict[str, Any]]:
    """Minimal SSE parse (from Spike B's test): one dict per event with id, event, raw data
    lines and the decoded data."""
    out: list[dict[str, Any]] = []
    for block in body.replace("\r\n", "\n").split("\n\n"):
        fields: dict[str, Any] = {}
        data: list[str] = []
        for line in block.split("\n"):
            if not line or line.startswith(":"):
                continue
            name, _, value = line.partition(":")
            value = value.removeprefix(" ")
            if name == "data":
                data.append(value)
            else:
                fields[name] = value
        if data:
            fields["data_lines"] = data
            fields["data"] = json.loads("\n".join(data))
            out.append(fields)
    return out
