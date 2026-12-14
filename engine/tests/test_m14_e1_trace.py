"""E1 (ADR-018 section 1.3): `GET /runs/{id}/trace`. Every `model_calls` row and every
`tool_call` event of the run, one item each, ordered by `start` (a tool's event time minus
its duration; a model call before a tool call at the same instant). Ordering and ties are
tested from rows and events written directly into the record, with a set clock (no
timing). An unknown cost is `null` with `unknown`, never 0; tool items have `none`;
`totals`; at most `TRACE_MAX` items with `truncated`; nothing private in the JSON; 404 for
an unknown run and 401 without the token."""

import json
from collections.abc import Iterator
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient

from app_factory import api, graph, trace
from app_factory.caps import Caps
from app_factory.config import Settings
from app_factory.record import Record, open_record
from app_factory.runner import Engine, auto_approve
from app_factory.types import ModelCallRecord

RUN = "r-20261207-0a0b0c"
T0 = datetime(2026, 12, 7, 1, 2, 3, 4000, tzinfo=UTC)
TOKEN = "m14-e1-test-token"
AUTH = {"Authorization": f"Bearer {TOKEN}"}
ITEM_KEYS = [
    "kind",
    "start",
    "stage",
    "round",
    "attempt",
    "what",
    "model",
    "server",
    "input_tokens",
    "output_tokens",
    "duration_ms",
    "cost_usd",
    "cost_status",
    "outcome",
    "error",
]


class SetClock:
    def __init__(self) -> None:
        self.now = T0

    def __call__(self) -> datetime:
        return self.now


@pytest.fixture
def rec(tmp_path: Path) -> Iterator[tuple[Record, SetClock]]:
    clock = SetClock()
    r = open_record(tmp_path / "r.sqlite", clock=clock)
    r.create_run(RUN, "MARKER-IDEA-e1 a todo app", Caps())
    yield r, clock
    r.close()


def _model(
    r: Record,
    ms: int,
    role: str,
    *,
    stage: str = "build",
    cost: float | None = None,
    status: str = "unknown",
    tokens: tuple[int | None, int | None] = (None, None),
    outcome: str = "ok",
    error: str | None = None,
    server: str = "custom",
) -> None:
    call = ModelCallRecord.model_validate(
        {
            "role": role,
            "model_id": "claude-sonnet",
            "at": T0 + timedelta(milliseconds=ms),
            "duration_ms": 40,
            "outcome": outcome,
            "input_tokens": tokens[0],
            "output_tokens": tokens[1],
            "cost_usd": cost,
            "cost_status": status,
            "error": error,
            "server": server,
        }
    )
    r.sink(RUN, stage, 0, 1).book(call)


def _tool(r: Record, clock: SetClock, end_ms: int, ms: int, tool: str, **extra: Any) -> None:
    clock.now = T0 + timedelta(milliseconds=end_ms)
    r.append_event(
        RUN, "tool_call", "build", {"tool": tool, "outcome": "ok", "duration_ms": ms, **extra}
    )


def test_items_are_ordered_by_start_with_model_before_tool_at_the_same_instant(
    rec: tuple[Record, SetClock],
) -> None:
    r, clock = rec
    # written out of order on purpose
    _tool(r, clock, 50, 50, "write_file")  # starts at T0 + 0 ms: ties with the first model
    _model(r, 20, "builder:r0:s2")
    _model(r, 0, "builder:r0:s1")
    _tool(r, clock, 30, 20, "read_file")  # starts at T0 + 10 ms
    _tool(r, clock, 70, 50, "list_files")  # starts at T0 + 20 ms: ties with the second model
    body = trace.run_trace(r, RUN)
    got = [(i["kind"], i["what"], i["start"]) for i in body["items"]]
    assert got == [
        ("model", "builder:r0:s1", "2026-12-07T01:02:03.004Z"),
        ("tool", "write_file", "2026-12-07T01:02:03.004Z"),
        ("tool", "read_file", "2026-12-07T01:02:03.014Z"),
        ("model", "builder:r0:s2", "2026-12-07T01:02:03.024Z"),
        ("tool", "list_files", "2026-12-07T01:02:03.024Z"),
    ]
    for item in body["items"]:
        assert list(item) == ITEM_KEYS


def test_two_tools_at_the_same_start_keep_their_event_order(
    rec: tuple[Record, SetClock],
) -> None:
    r, clock = rec
    _tool(r, clock, 100, 100, "first")
    _tool(r, clock, 90, 90, "second")
    assert [i["what"] for i in trace.run_trace(r, RUN)["items"]] == ["first", "second"]


def test_model_and_tool_items_carry_their_fields(rec: tuple[Record, SetClock]) -> None:
    r, clock = rec
    _model(r, 0, "builder:r0", tokens=(5120, 812), status="unknown")
    _model(r, 1, "reviewer:r0", stage="review", cost=0.0123, status="reported", tokens=(10, 2))
    _model(r, 2, "shape", stage="shape", outcome="error", error="ModelDeadlineError")
    _tool(r, clock, 100, 12, "write_file", path="abc123hash", chars=900)
    items = trace.run_trace(r, RUN)["items"]
    assert items[0] == {
        "kind": "model",
        "start": "2026-12-07T01:02:03.004Z",
        "stage": "build",
        "round": 0,
        "attempt": 1,
        "what": "builder:r0",
        "model": "claude-sonnet",
        "server": "custom",
        "input_tokens": 5120,
        "output_tokens": 812,
        "duration_ms": 40,
        "cost_usd": None,
        "cost_status": "unknown",
        "outcome": "ok",
        "error": None,
    }
    assert items[1]["cost_usd"] == 0.0123 and items[1]["cost_status"] == "reported"
    assert items[2]["outcome"] == "error" and items[2]["error"] == "ModelDeadlineError"
    assert items[3] == {
        "kind": "tool",
        "start": "2026-12-07T01:02:03.092Z",
        "stage": "build",
        "round": None,
        "attempt": None,
        "what": "write_file",
        "model": None,
        "server": None,
        "input_tokens": None,
        "output_tokens": None,
        "duration_ms": 12,
        "cost_usd": None,
        "cost_status": "none",
        "outcome": "ok",
        "error": None,
    }


def test_an_unknown_cost_is_null_never_zero_and_totals_add_up(
    rec: tuple[Record, SetClock],
) -> None:
    r, clock = rec
    _model(r, 0, "shape", stage="shape", cost=None, status="unknown", tokens=(100, None))
    _model(r, 1, "builder:r0", cost=0.25, status="reported", tokens=(1000, 200))
    _model(r, 2, "reviewer:r0", stage="review", cost=0.0, status="local", tokens=(50, 5))
    _tool(r, clock, 10, 5, "write_file")
    _tool(r, clock, 20, 5, "run_check")
    body = trace.run_trace(r, RUN)
    unknown = body["items"][0]
    assert unknown["cost_usd"] is None and unknown["cost_status"] == "unknown"
    assert body["totals"] == {
        "model_calls": 3,
        "tool_calls": 2,
        "input_tokens": 1150,
        "output_tokens": 205,
        "tokens_missing": 1,
        "cost": {"known_usd": 0.25, "unknown_calls": 1},
    }
    assert body["truncated"] == 0
    zero = [i["cost_status"] for i in body["items"] if i["cost_usd"] == 0]
    assert zero == ["local"]  # a zero cost only where the server said so
    assert json.loads(json.dumps(body))["items"][0]["cost_usd"] is None
    assert [i["cost_status"] for i in body["items"] if i["kind"] == "tool"] == ["none"] * 2


def test_at_most_trace_max_items_with_the_rest_counted(
    rec: tuple[Record, SetClock], monkeypatch: pytest.MonkeyPatch
) -> None:
    assert trace.TRACE_MAX == 2000
    monkeypatch.setattr(trace, "TRACE_MAX", 3)
    r, clock = rec
    for n in range(4):
        _model(r, n * 10, f"builder:r0:s{n + 1}")
    _tool(r, clock, 5, 5, "write_file")
    body = trace.run_trace(r, RUN)
    assert [i["what"] for i in body["items"]] == ["builder:r0:s1", "write_file", "builder:r0:s2"]
    assert body["truncated"] == 2
    assert body["totals"]["model_calls"] == 4 and body["totals"]["tool_calls"] == 1


def test_other_runs_rows_are_not_in_the_trace(rec: tuple[Record, SetClock]) -> None:
    r, clock = rec
    r.create_run("r-20261207-ffffff", "other", Caps())
    r.sink("r-20261207-ffffff", "shape", 0, 1).book(
        ModelCallRecord(
            role="shape", model_id="m", at=T0, duration_ms=1, outcome="ok", cost_status="scripted"
        )
    )
    clock.now = T0
    r.append_event("r-20261207-ffffff", "tool_call", "build", {"tool": "x", "duration_ms": 1})
    body = trace.run_trace(r, RUN)
    assert body["items"] == [] and body["totals"]["model_calls"] == 0


# --- through the API, on a real scripted run ---


@pytest.fixture
def engine(tmp_settings: Settings) -> Iterator[Engine]:
    e = Engine(tmp_settings)
    yield e
    e.close()


def _client(engine: Engine) -> TestClient:
    return TestClient(api.create_app(engine, engine.record, TOKEN, graph.graph_description()))


def test_the_api_serves_a_real_runs_trace_with_nothing_private(engine: Engine) -> None:
    marker = "MARKER-IDEA-e1-7f3"
    run_id = engine.start(f"{marker} a shopping list")
    auto_approve(engine, run_id)
    engine.record.append_event(
        run_id,
        "tool_call",
        "build",
        {"tool": "write_file", "outcome": "ok", "duration_ms": 3, "path": "PATHHASH9f", "chars": 7},
    )
    resp = _client(engine).get(f"/runs/{run_id}/trace", headers=AUTH)
    assert resp.status_code == 200
    body = resp.json()
    calls = engine.record.model_calls(run_id)
    assert body["run_id"] == run_id
    assert len([i for i in body["items"] if i["kind"] == "model"]) == len(calls) > 0
    assert len([i for i in body["items"] if i["kind"] == "tool"]) == 1
    assert {i["what"] for i in body["items"]} >= {"shape", "builder:r0", "write_file"}
    text = resp.text
    values = engine.state(run_id).values
    spec_text = str(values["spec"]["text"])
    for private in (marker, "PATHHASH9f", spec_text[:40], str(values["spec"]["title"])):
        assert private not in text
    assert '"chars"' not in text and '"path"' not in text


def test_an_unknown_run_is_404_and_no_token_is_401(engine: Engine) -> None:
    client = _client(engine)
    resp = client.get("/runs/r-20261207-dddddd/trace", headers=AUTH)
    assert resp.status_code == 404
    assert resp.json() == {"detail": {"error": "run not found"}}
    run_id = engine.start("a todo app")
    assert client.get(f"/runs/{run_id}/trace").status_code == 401
    bad = {"Authorization": "Bearer wrong-token-wrong-token-wrong-token"}
    assert client.get(f"/runs/{run_id}/trace", headers=bad).status_code == 401


def test_an_outside_builders_rows_are_booked_at_the_invocations_start() -> None:
    """Review fix 2: the trace reads `at` as a call's start, so an outside invocation's
    rows carry the time it started, not the time it was booked after the build."""
    import time
    from types import SimpleNamespace

    from app_factory import outside_builder

    booked: list[ModelCallRecord] = []
    req = SimpleNamespace(round=1, sink=SimpleNamespace(book=booked.append))
    seen = outside_builder.Seen(
        steps=[
            {"input": 10, "output": 2, "cost": 0.01},
            {"input": 20, "output": 3, "cost": 0.02},
        ]
    )
    import threading

    started = time.monotonic() - 30.0  # the invocation ran for 30 s
    before = datetime.now(UTC)
    outside_builder._book_rows(
        req,  # type: ignore[arg-type]
        "opencode",
        1,
        seen,
        threading.Lock(),
        False,
        False,
        started,
    )
    assert len(booked) == 2
    for row in booked:
        assert row.at is not None
        assert before - timedelta(seconds=32) <= row.at <= before - timedelta(seconds=28)
    assert booked[-1].duration_ms >= 29_000
