"""E4 (ADR-018 section 4): the trust number per kind of app, shown only. `GET /trust` per
kind (`runs.target`, `null` for runs from before); the layout signal counts only
person-approved picks (`api`, `cli`), `origin_rank` 1 as first (adjusted included); the
result signal counts runs whose last result approval was a person's (a run whose last
answer was `cli-auto` is left out even after an earlier person answer); below 5 of either
signal `number` is null, else the lower share, two places; no kind without a counted run;
no module in `src/app_factory` but `runner.py` imports `trust`; a run in a kind with trust
1.0 still stops at the spec and the result approval."""

import ast
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient

import app_factory
from app_factory import api, graph, runner, trust
from app_factory.caps import Caps
from app_factory.config import Settings
from app_factory.record import Record, open_record
from app_factory.runner import Engine

TOKEN = "m14-e4-test-token"
AUTH = {"Authorization": f"Bearer {TOKEN}"}


@pytest.fixture
def rec(tmp_path: Path) -> Iterator[Record]:
    r = open_record(tmp_path / "r.sqlite")
    yield r
    r.close()


_n = iter(range(1, 10_000))


def _run(
    r: Record,
    target: str | None = "web-small",
    *,
    pick: int | None = None,
    adjusted: bool = False,
    spec_by: str | None = "api",
    results: list[tuple[str, str]] | None = None,
) -> str:
    """A run written directly: its target, a layout pick (its origin rank), the spec
    approval's `by`, and its result answers in order (decision, by)."""
    run_id = f"r-20261207-{next(_n):06x}"
    r.create_run(run_id, "idea", Caps())
    if target is not None:
        r.set_plan_facts(run_id, target, [], [])
    if pick is not None:
        r.append_event(
            run_id,
            "layout_picked",
            "approve_spec",
            {"name": "x", "origin_rank": pick, "adjusted": adjusted, "adjusts": int(adjusted)},
        )
    if spec_by is not None:
        r.record_approval(run_id, "spec", "approve", spec_by, f"{run_id}-spec")
    for n, (decision, by) in enumerate(results or []):
        r.record_approval(run_id, "result", decision, by, f"{run_id}-result-{n}")
    return run_id


def _kind(body: dict[str, Any], kind: str | None) -> dict[str, Any]:
    (found,) = [k for k in body["kinds"] if k["kind"] == kind]
    return found


def test_the_number_is_the_lower_share_per_kind(rec: Record) -> None:
    for rank in (1, 1, 1, 2):
        _run(rec, pick=rank, results=[("accept", "api")])
    _run(rec, pick=1, adjusted=True, results=[("accept", "cli")])  # adjusted from the first
    for _ in range(2):
        _run(rec, pick=None, results=[("accept", "api")])  # offered no layouts
    for _ in range(2):
        _run(rec, pick=None, results=[("correct", "api")])
    body = trust.trust(rec)
    assert body["min_runs"] == 5
    web = _kind(body, "web-small")
    assert web == {
        "kind": "web-small",
        "layout": {"first": 4, "picked": 5},
        "accepted": {"without": 7, "answered": 9},
        "number": 0.78,
    }


def test_only_a_persons_answers_count(rec: Record) -> None:
    _run(rec, pick=1, spec_by="cli-auto", results=[("accept", "cli-auto")])
    _run(rec, pick=1, spec_by="eval", results=[("accept", "unknown")])
    _run(rec, pick=2, spec_by="cli", results=[("accept", "api"), ("correct", "cli-auto")])
    _run(rec, pick=1, spec_by="api", results=[("correct", "cli-auto"), ("accept", "api")])
    web = _kind(trust.trust(rec), "web-small")
    assert web["layout"] == {"first": 1, "picked": 2}
    assert web["accepted"] == {"without": 1, "answered": 1}  # the last answer decides
    assert web["number"] is None


def test_below_five_of_either_signal_there_is_no_number(rec: Record) -> None:
    for _ in range(5):
        _run(rec, pick=1, results=[("accept", "api")])
    assert _kind(trust.trust(rec), "web-small")["number"] == 1.0
    for _ in range(4):
        _run(rec, "flutter-android", pick=1, results=[("accept", "api")])
    _run(rec, "flutter-android", pick=None, results=[("accept", "api")])
    flutter = _kind(trust.trust(rec), "flutter-android")
    assert flutter["layout"]["picked"] == 4 and flutter["accepted"]["answered"] == 5
    assert flutter["number"] is None


def test_runs_from_before_form_the_null_kind_and_empty_kinds_are_left_out(rec: Record) -> None:
    assert trust.trust(rec) == {"min_runs": 5, "kinds": []}
    _run(rec, None, pick=1, results=[("accept", "api")])
    _run(rec, None, pick=2, results=[("correct", "api")])
    _run(rec, "flutter-android", pick=1, spec_by="cli-auto", results=[("accept", "cli-auto")])
    _run(rec, "web-small", pick=None, spec_by=None, results=[])
    body = trust.trust(rec)
    assert [k["kind"] for k in body["kinds"]] == [None]
    assert _kind(body, None) == {
        "kind": None,
        "layout": {"first": 1, "picked": 2},
        "accepted": {"without": 1, "answered": 2},
        "number": None,
    }


def test_only_the_runner_imports_trust() -> None:
    src = Path(app_factory.__file__).parent
    importers = set()
    for path in sorted(src.rglob("*.py")):
        tree = ast.parse(path.read_text(encoding="utf-8"))
        for node in ast.walk(tree):
            names: list[str] = []
            if isinstance(node, ast.Import):
                names = [a.name for a in node.names]
            elif isinstance(node, ast.ImportFrom):
                mod = node.module or ""
                names = [mod] + [f"{mod}.{a.name}" for a in node.names]
            if any(n in ("app_factory.trust", "trust") for n in names):
                importers.add(path.name)
    assert importers == {"runner.py"}


# --- real runs: shown only, nothing skips an approval ---


@pytest.fixture
def engine(tmp_settings: Settings) -> Iterator[Engine]:
    e = Engine(tmp_settings)
    yield e
    e.close()


def _person_run(engine: Engine) -> str:
    run_id = engine.start("a todo app")
    pending = engine.view(run_id).pending or {}
    layouts = pending.get("layouts") or []
    assert layouts, "the happy scenario offers layouts"
    answer = {
        "decision": "approve",
        "overrides": runner.proposed_overrides(pending),
        "criteria": runner.proposed_criteria(pending),
        "layout": layouts[0]["name"],
    }
    assert engine.answer(run_id, "spec", answer, "api").waiting_for == "result"
    view = engine.answer(run_id, "result", {"decision": "accept"}, "api")
    assert view.summary.status == "delivered"
    return run_id


def test_a_kind_with_trust_one_still_stops_at_both_approvals(engine: Engine) -> None:
    for _ in range(5):
        _person_run(engine)
    client = TestClient(api.create_app(engine, engine.record, TOKEN, graph.graph_description()))
    resp = client.get("/trust", headers=AUTH)
    assert resp.status_code == 200
    web = _kind(resp.json(), "web-small")
    assert web["number"] == 1.0
    assert web["layout"] == {"first": 5, "picked": 5}
    run_id = engine.start("a sixth todo app")
    assert engine.view(run_id).waiting_for == "spec"
    pending = engine.view(run_id).pending or {}
    answer = {
        "decision": "approve",
        "overrides": runner.proposed_overrides(pending),
        "criteria": runner.proposed_criteria(pending),
    }
    view = engine.answer(run_id, "spec", answer, "api")
    assert view.waiting_for == "result" and view.summary.status == "waiting"
    assert client.get("/trust").status_code == 401
