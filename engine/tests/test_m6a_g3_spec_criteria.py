"""G3 (ADR-009 section 2): shape proposes criteria (no `id` accepted); code validates them,
drops the invalid ones with a reason and sets the ids. At the spec approval `criteria` is
required on approve while some are proposed (422 otherwise), holds only proposed ids, no
duplicates. The kept records reach `plan.criteria`; criteria fixed at run creation replace
the proposals; old checkpoints run. Scenario `criteria`: three valid proposals and one with
a `text=` selector."""

import dataclasses
import json
import time
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient

from app_factory import api, cli, graph, nodes, scenarios
from app_factory.config import Settings
from app_factory.errors import InvalidAnswerError
from app_factory.runner import Engine
from app_factory.scenarios_spec import CRITERIA_PROPOSED
from app_factory.scripted import ScriptedModels, structured
from app_factory.state import ShapeReply
from proc import run_id_of

IDS = ["c01", "c02", "c03"]
FIXED = [
    {"says": "Fixed one", "expect": [{"visible": "h1"}]},
    {"says": "Fixed two", "expect": [{"absent": ".error"}]},
]


@pytest.fixture
def settings(tmp_settings: Settings) -> Settings:
    return dataclasses.replace(tmp_settings, scenario="criteria")


@pytest.fixture
def engine(settings: Settings) -> Iterator[Engine]:
    engine = Engine(settings)
    yield engine
    engine.close()


def _values(engine: Engine, run_id: str) -> dict[str, Any]:
    return dict(engine.state(run_id).values)


def _pending_spec(engine: Engine, run_id: str) -> dict[str, Any]:
    view = engine.view(run_id)
    assert view.waiting_for == "spec" and view.pending is not None
    return view.pending["spec"]


# --- shape ---


def test_shape_validates_drops_with_a_reason_and_sets_ids(engine: Engine) -> None:
    run_id = engine.start("a shopping list")
    spec = _pending_spec(engine, run_id)
    assert [c["id"] for c in spec["criteria"]] == IDS
    assert [c["says"] for c in spec["criteria"]] == [c["says"] for c in CRITERIA_PROPOSED[:3]]
    (dropped,) = spec["criteria_dropped"]
    assert dropped["says"] == "The button says Add"
    assert "visible" in dropped["reason"] and "text=" not in dropped["reason"]
    assert spec["criteria_fixed"] is False


def test_a_model_cannot_set_ids(settings: Settings) -> None:
    sc = scenarios.load("criteria", settings.data_dir)
    assert isinstance(sc.models, ScriptedModels)
    sc.models._replies["shape"] = structured(
        ShapeReply,
        {
            "title": "t",
            "text": "x",
            "criteria": [
                {"id": "c07", "says": "has an id", "expect": [{"visible": "h1"}]},
                {"says": "no id", "expect": [{"visible": "h1"}]},
            ],
        },
    )
    engine = Engine(settings, plugs=sc.plugs, models=sc.models)
    try:
        spec = _pending_spec(engine, engine.start("x"))
        assert [c["id"] for c in spec["criteria"]] == ["c01"]
        assert spec["criteria"][0]["says"] == "no id"
        assert spec["criteria_dropped"][0]["says"] == "has an id"
    finally:
        engine.close()


# --- the approval ---


def test_approve_without_criteria_while_some_are_proposed_is_refused(engine: Engine) -> None:
    run_id = engine.start("a shopping list")
    with pytest.raises(InvalidAnswerError) as info:
        engine.answer(run_id, "spec", {"decision": "approve"}, "t")
    assert info.value.fields == ["criteria"]


@pytest.mark.parametrize("chosen", [["c09"], ["c01", "c01"], ["c01", "x"]])
def test_unknown_or_duplicate_ids_are_refused(engine: Engine, chosen: list[str]) -> None:
    run_id = engine.start("a shopping list")
    with pytest.raises(InvalidAnswerError) as info:
        engine.answer(run_id, "spec", {"decision": "approve", "criteria": chosen}, "t")
    assert info.value.fields == ["criteria"]
    assert engine.view(run_id).waiting_for == "spec"  # nothing changed


def test_the_kept_records_reach_plan_criteria(engine: Engine) -> None:
    run_id = engine.start("a shopping list")
    proposed = _pending_spec(engine, run_id)["criteria"]
    view = engine.answer(run_id, "spec", {"decision": "approve", "criteria": ["c01", "c03"]}, "t")
    values = _values(engine, run_id)
    kept = [proposed[0], proposed[2]]
    assert values["spec_approval"]["criteria"] == kept
    assert values["plan"]["criteria"] == kept
    assert view.pending is not None and view.pending["criteria"] == kept  # result payload


def test_keeping_none_is_allowed_and_reject_needs_no_list(engine: Engine) -> None:
    run_id = engine.start("a shopping list")
    engine.answer(run_id, "spec", {"decision": "approve", "criteria": []}, "t")
    assert _values(engine, run_id)["plan"]["criteria"] == []
    other = engine.start("another")
    view = engine.answer(other, "spec", {"decision": "reject"}, "t")
    assert view.summary.stop_reason == "spec-rejected"
    assert _values(engine, other)["spec_approval"]["criteria"] == []


def test_an_edited_spec_keeps_its_criteria(engine: Engine) -> None:
    run_id = engine.start("a shopping list")
    engine.answer(
        run_id,
        "spec",
        {"decision": "approve", "criteria": IDS, "edited_text": "A list page."},
        "t",
    )
    values = _values(engine, run_id)
    assert values["spec"]["text"] == "A list page."
    assert [c["id"] for c in values["spec"]["criteria"]] == IDS
    assert [c["id"] for c in values["plan"]["criteria"]] == IDS


def test_plan_reads_only_the_approval_and_reparses_it(engine: Engine) -> None:
    run_id = engine.start("a shopping list")
    state: Any = {
        **_values(engine, run_id),
        "spec_approval": {"decision": "approve", "criteria": []},
    }
    update, _ = nodes.plan(state, engine.ctx)
    assert update["plan"]["criteria"] == []  # spec.criteria alone is never used
    tampered = {**state["spec"]["criteria"][0], "expect": [{"visible": "xpath=//a"}]}
    bad: Any = {**state, "spec_approval": {"criteria": [tampered]}}
    with pytest.raises(ValueError):
        nodes.plan(bad, engine.ctx)


# --- criteria fixed at run creation ---


def test_fixed_criteria_replace_the_proposals(engine: Engine) -> None:
    run_id = engine.start("a shopping list", criteria=FIXED)
    spec = _pending_spec(engine, run_id)
    assert [(c["id"], c["says"]) for c in spec["criteria"]] == [
        ("c01", "Fixed one"),
        ("c02", "Fixed two"),
    ]
    assert spec["criteria_fixed"] is True and spec["criteria_dropped"] == []
    assert spec["criteria_ignored"] == len(CRITERIA_PROPOSED)
    engine.answer(run_id, "spec", {"decision": "approve", "criteria": ["c01", "c02"]}, "t")
    assert [c["says"] for c in _values(engine, run_id)["plan"]["criteria"]] == [
        "Fixed one",
        "Fixed two",
    ]


def test_invalid_fixed_criteria_create_no_run(engine: Engine) -> None:
    with pytest.raises(ValueError, match=r"criteria\[1\]"):
        engine.start("x", criteria=[FIXED[0], {"says": "bad", "expect": [{"visible": "//a"}]}])
    assert engine.runs() == []


# --- old runs ---


def test_an_old_checkpoint_without_criteria_runs(
    tmp_settings: Settings, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Shape, the payload and plan as before ADR-009: no `spec.criteria`, no
    `spec_approval.criteria`, no `plan.criteria`."""
    real_plan = nodes.STAGES["plan"]

    def old_shape(state: Any, ctx: Any, at: Any = None) -> tuple[dict[str, Any], str]:
        return {"spec": {"title": "t", "text": "A one-page web app.", "questions": []}}, (
            "approve_spec"
        )

    def old_payload(state: Any) -> dict[str, Any]:
        return {"kind": "spec", "spec": state.get("spec", {}), "questions": []}

    def old_plan(state: Any, ctx: Any, at: Any = None) -> tuple[dict[str, Any], str]:
        approval = {k: v for k, v in state.get("spec_approval", {}).items() if k != "criteria"}
        old: Any = {**state, "spec_approval": approval}
        update, goto = real_plan(old, ctx, at)
        plan = {k: v for k, v in update["plan"].items() if k != "criteria"}
        return {**update, "plan": plan}, goto

    monkeypatch.setitem(nodes.STAGES, "shape", old_shape)
    monkeypatch.setitem(nodes.STAGES, "plan", old_plan)
    monkeypatch.setattr(nodes, "spec_payload", old_payload)
    engine = Engine(tmp_settings)
    try:
        run_id = engine.start("a todo app")
        view = engine.answer(run_id, "spec", {"decision": "approve"}, "t")
        assert view.waiting_for == "result"
        assert view.pending is not None and view.pending["criteria"] == []
        view = engine.answer(run_id, "result", {"decision": "accept"}, "t")
        assert view.summary.status == "delivered"
    finally:
        engine.close()


def test_happy_still_proposes_none(tmp_settings: Settings) -> None:
    engine = Engine(tmp_settings)
    try:
        run_id = engine.start("a todo app")
        spec = _pending_spec(engine, run_id)
        assert spec["criteria"] == [] and spec["criteria_dropped"] == []
        view = engine.answer(run_id, "spec", {"decision": "approve"}, "t")
        assert view.waiting_for == "result"
    finally:
        engine.close()


# --- the API ---

TOKEN = "g3-test-token"
AUTH = {"Authorization": f"Bearer {TOKEN}"}


def test_api_answers_422_naming_criteria(engine: Engine) -> None:
    app = api.create_app(engine, engine.record, TOKEN, graph.graph_description(), poll_seconds=0.05)
    client = TestClient(app)
    run_id = client.post("/runs", headers=AUTH, json={"idea": "a list"}).json()["run_id"]
    deadline = time.monotonic() + 20
    while True:
        view = client.get(f"/runs/{run_id}", headers=AUTH).json()
        if view["waiting_for"] == "spec" and view["summary"]["status"] == "waiting":
            break
        assert time.monotonic() < deadline
        time.sleep(0.05)
    assert [c["id"] for c in view["pending"]["spec"]["criteria"]] == IDS
    for answer in ({"decision": "approve"}, {"decision": "approve", "criteria": ["c99"]}):
        resp = client.post(
            f"/runs/{run_id}/answer", headers=AUTH, json={"kind": "spec", "answer": answer}
        )
        assert resp.status_code == 422
        assert "criteria" in json.dumps(resp.json())
    resp = client.post(
        f"/runs/{run_id}/answer",
        headers=AUTH,
        json={"kind": "spec", "answer": {"decision": "approve", "criteria": ["c02"]}},
    )
    assert resp.status_code in (200, 202)


# --- the CLI ---


@pytest.fixture
def data(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    data = tmp_path / "data"
    monkeypatch.setenv("FACTORY_DATA_DIR", str(data))
    monkeypatch.setenv("FACTORY_ENV_FILE", str(tmp_path / ".env"))
    monkeypatch.setenv("FACTORY_SCENARIO", "criteria")
    return data


def _state(data: Path, run_id: str) -> dict[str, Any]:
    engine = Engine(Settings.for_data_dir(data, env_file=data.parent / ".env"))
    try:
        return _values(engine, run_id)
    finally:
        engine.close()


def test_cli_criteria_flags(data: Path, capsys: pytest.CaptureFixture[str]) -> None:
    assert cli.main(["run", "a list"]) == 0
    run_id = run_id_of(capsys.readouterr().out)
    assert cli.main(["show", run_id]) == 0
    out = capsys.readouterr().out
    assert "criterion proposed: c01: The page has a heading" in out
    assert "criterion dropped: " in out
    assert cli.main(["answer", run_id, "spec", "--approve"]) == cli.EXIT_REFUSED
    assert "invalid answer: criteria" in capsys.readouterr().err
    for flags in (
        ["--criteria", ""],
        ["--criteria", "c01", "--no-criteria"],
        ["--criteria", "c01,,c02"],
    ):
        assert cli.main(["answer", run_id, "spec", "--approve", *flags]) == cli.EXIT_USAGE
    assert cli.main(["answer", run_id, "result", "--accept", "--no-criteria"]) == cli.EXIT_USAGE
    assert cli.main(["answer", run_id, "spec", "--approve", "--criteria", "c02"]) == 0
    capsys.readouterr()
    assert [c["id"] for c in _state(data, run_id)["plan"]["criteria"]] == ["c02"]


def test_cli_no_criteria_and_auto_approve(data: Path, capsys: pytest.CaptureFixture[str]) -> None:
    assert cli.main(["run", "a list"]) == 0
    run_id = run_id_of(capsys.readouterr().out)
    assert cli.main(["answer", run_id, "spec", "--approve", "--no-criteria"]) == 0
    capsys.readouterr()
    assert _state(data, run_id)["plan"]["criteria"] == []
    assert cli.main(["run", "a list", "--auto-approve"]) == 0
    out = capsys.readouterr().out
    assert "status delivered" in out
    assert [c["id"] for c in _state(data, run_id_of(out))["plan"]["criteria"]] == IDS


def test_cli_criteria_file(data: Path, tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    good = tmp_path / "case.json"
    good.write_text(json.dumps(FIXED))
    assert cli.main(["run", "a list", "--criteria-file", str(good)]) == 0
    run_id = run_id_of(capsys.readouterr().out)
    assert _state(data, run_id)["fixed_criteria"][1]["says"] == "Fixed two"
    bad = tmp_path / "bad.json"
    for text in ("{", json.dumps({"a": 1}), json.dumps([{"says": "SECRET", "expect": []}])):
        bad.write_text(text)
        assert cli.main(["run", "a list", "--criteria-file", str(bad)]) == cli.EXIT_USAGE
        assert "SECRET" not in capsys.readouterr().err
    assert cli.main(["run", "x", "--criteria-file", str(tmp_path / "missing.json")]) == 2
