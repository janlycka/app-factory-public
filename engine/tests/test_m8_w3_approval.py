"""W3: the spec approval with layouts (ADR-014 section 3).

The approval carries layouts with their SVG and `adjusts_left`; approve with a layout
stores `spec_approval.wireframe`, `plan.wireframe` and writes `wireframe.svg`; approve
without one stores none; an unknown name is refused; adjust goes back to `layouts`, makes
one call, puts the adjusted layout first with its `origin_rank`, sets no approval; the
fourth adjust is refused with 409 before anything runs; a kill during an adjust does not
repeat a finished call; `layout_picked` is recorded once per answer.
"""

import dataclasses
import time
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient
from pydantic import ValidationError

from app_factory import api, eval_c, graph, nodes, wireframe
from app_factory.config import Settings
from app_factory.errors import AdjustLimitError, InvalidAnswerError
from app_factory.runner import Engine, auto_approve
from app_factory.scenarios_spec import ADJUSTED_LAYOUT, HAPPY_LAYOUTS
from app_factory.scripted import say
from app_factory.state import SpecAnswer

TOKEN = "w3-test-token"
AUTH = {"Authorization": f"Bearer {TOKEN}"}
WAIT_SECONDS = 30.0


@pytest.fixture
def engine(tmp_settings: Settings) -> Iterator[Engine]:
    eng = Engine(tmp_settings)
    yield eng
    eng.close()


def _events(engine: Engine, run_id: str, kind: str) -> list[dict[str, Any]]:
    return [e.data for e in engine.record.events_after(0, run_id) if e.type == kind]


def _roles(engine: Engine, run_id: str) -> list[str]:
    return [str(d["role"]) for d in _events(engine, run_id, "model_call")]


def _pending(engine: Engine, run_id: str) -> dict[str, Any]:
    view = engine.view(run_id)
    assert view.waiting_for == "spec" and view.pending is not None
    return view.pending


def _adjust(engine: Engine, run_id: str, layout: str, text: str = "button first") -> Any:
    answer = {"decision": "adjust", "layout": layout, "adjust": text}
    return engine.answer(run_id, "spec", answer, "t")


def _svg(engine: Engine, run_id: str) -> Any:
    return engine.settings.artifacts_dir / run_id / "wireframe.svg"


# --- the payload ---


def test_the_payload_carries_layouts_with_svg_and_adjusts_left(engine: Engine) -> None:
    run_id = engine.start("a todo app")
    pending = _pending(engine, run_id)
    assert set(pending) >= {"kind", "spec", "questions", "layouts", "adjusts_left"}
    assert "layouts" not in pending["spec"]
    assert pending["adjusts_left"] == wireframe.ADJUSTS_MAX == 3
    shown = pending["layouts"]
    assert [x["name"] for x in shown] == [x["name"] for x in HAPPY_LAYOUTS]
    for rank, item in enumerate(shown, 1):
        assert set(item) == {"name", "why", "boxes", "svg", "adjusted", "origin_rank"}
        assert item["origin_rank"] == rank and item["adjusted"] is False
        layout = wireframe.Layout.model_validate({k: v for k, v in item.items() if k != "svg"})
        assert item["svg"] == wireframe.svg(layout)
        assert all(set(b) == {"id", "role", "label", "col", "span", "row", "rows"}
                   for b in item["boxes"])  # fmt: skip


# --- approve ---


def test_approve_with_a_layout_stores_the_wireframe_and_writes_the_svg(engine: Engine) -> None:
    run_id = engine.start("a todo app")
    pending = _pending(engine, run_id)
    second = pending["layouts"][1]
    view = engine.answer(run_id, "spec", {"decision": "approve", "layout": second["name"]}, "t")
    assert view.waiting_for == "result"
    values = engine.state(run_id).values
    picked = {k: v for k, v in second.items() if k != "svg"}
    assert values["spec_approval"]["wireframe"] == picked
    assert values["spec_approval"]["layout"] == second["name"]
    assert values["plan"]["wireframe"] == picked
    assert _svg(engine, run_id).read_text(encoding="utf-8") == second["svg"]
    assert _events(engine, run_id, "layout_picked") == [
        {"name": second["name"], "origin_rank": 2, "adjusted": False, "adjusts": 0}
    ]


def test_approve_without_a_layout_stores_none(engine: Engine) -> None:
    run_id = engine.start("a todo app")
    view = engine.answer(run_id, "spec", {"decision": "approve"}, "t")
    assert view.waiting_for == "result"
    values = engine.state(run_id).values
    assert values["spec_approval"]["wireframe"] is None
    assert values["plan"]["wireframe"] is None
    assert not _svg(engine, run_id).exists()
    assert _events(engine, run_id, "layout_picked") == []


def test_plan_reads_only_the_approval_and_reparses_it(engine: Engine) -> None:
    run_id = engine.start("a todo app")
    state = dict(engine.state(run_id).values)
    good = wireframe.parse(state["layouts"][0])
    assert good is not None
    # `layouts` alone is never a wireframe
    state["spec_approval"] = {"decision": "approve", "criteria": []}
    assert nodes.plan(state, engine.ctx)[0]["plan"]["wireframe"] is None  # type: ignore[arg-type]
    state["spec_approval"]["wireframe"] = good.model_dump()
    plan = nodes.plan(state, engine.ctx)[0]["plan"]  # type: ignore[arg-type]
    assert plan["wireframe"] == good.model_dump()
    # a tampered record does not pass
    bad = {**good.model_dump(), "boxes": [{"role": "script"}]}
    state["spec_approval"]["wireframe"] = bad
    assert nodes.plan(state, engine.ctx)[0]["plan"]["wireframe"] is None  # type: ignore[arg-type]
    assert nodes.plan_wireframe({"run_id": "r", "plan": {"wireframe": bad}}) is None


# --- refused answers ---


@pytest.mark.parametrize(
    "answer",
    [
        {"decision": "approve", "layout": "No such layout"},
        {"decision": "adjust", "layout": "No such layout", "adjust": "wider"},
    ],
)
def test_an_unknown_name_is_refused(engine: Engine, answer: dict[str, Any]) -> None:
    run_id = engine.start("a todo app")
    calls = len(_roles(engine, run_id))
    with pytest.raises(InvalidAnswerError) as err:
        engine.answer(run_id, "spec", answer, "t")
    assert err.value.fields == ["layout"]
    assert engine.view(run_id).waiting_for == "spec"
    assert len(_roles(engine, run_id)) == calls


@pytest.mark.parametrize(
    ("answer", "fields"),
    [
        ({"decision": "adjust", "layout": "Stacked"}, ["adjust"]),
        ({"decision": "adjust", "adjust": "wider"}, ["layout"]),
        ({"decision": "adjust", "layout": "Stacked", "adjust": "   "}, ["adjust"]),
        ({"decision": "adjust"}, ["adjust", "layout"]),
        ({"decision": "reject", "layout": "Stacked"}, ["layout"]),
        ({"decision": "reject", "adjust": "x"}, ["adjust"]),
        ({"decision": "approve", "layout": "Stacked", "adjust": "x"}, ["adjust"]),
        ({"decision": "adjust", "layout": "Stacked", "adjust": "x" * 301}, ["adjust"]),
    ],
)
def test_answer_rules(engine: Engine, answer: dict[str, Any], fields: list[str]) -> None:
    run_id = engine.start("a todo app")
    with pytest.raises(InvalidAnswerError) as err:
        engine.answer(run_id, "spec", answer, "t")
    assert err.value.fields == fields


ADJUST = {"decision": "adjust", "layout": "Stacked", "adjust": "wider"}


@pytest.mark.parametrize(
    ("extra", "field"),
    [
        ({"edited_text": "my own spec"}, "edited_text"),
        ({"answers": {"q1": "yes"}}, "answers"),
        ({"overrides": []}, "overrides"),
        ({"criteria": ["c01"]}, "criteria"),
    ],
)
def test_adjust_refuses_what_it_would_drop(
    engine: Engine, extra: dict[str, Any], field: str
) -> None:
    """Review fix 1: an adjust keeps the spec as shown, so edits sent with it would be lost
    without a word; they are refused (422) instead, and nothing runs."""
    with pytest.raises(ValidationError, match=field):
        SpecAnswer.model_validate({**ADJUST, **extra})
    run_id = engine.start("a todo app")
    calls = len(_roles(engine, run_id))
    with pytest.raises(InvalidAnswerError) as err:
        engine.answer(run_id, "spec", {**ADJUST, **extra}, "t")
    assert err.value.fields == [field]
    assert engine.view(run_id).waiting_for == "spec"
    assert len(_roles(engine, run_id)) == calls


def test_auto_approve_picks_the_first_offered_layout(engine: Engine) -> None:
    """Review fix 4: an unattended run picks `layouts[0]` (origin_rank 1), so it builds
    against a wireframe like a person's run would."""
    run_id = engine.start("a todo app")
    first = _pending(engine, run_id)["layouts"][0]
    assert first["origin_rank"] == 1
    assert auto_approve(engine, run_id).summary.status == "delivered"
    values = engine.state(run_id).values
    assert values["spec_approval"]["wireframe"]["name"] == first["name"]
    assert values["plan"]["wireframe"]["origin_rank"] == 1
    assert _events(engine, run_id, "layout_picked") == [
        {"name": first["name"], "origin_rank": 1, "adjusted": False, "adjusts": 0}
    ]


def test_auto_approve_without_layouts_sends_none(tmp_settings: Settings, tmp_path: Path) -> None:
    """Evaluation C runs with layouts off: no layout is offered, none is sent, its runs do
    what they did before M8."""
    settings = eval_c.data_settings(tmp_settings, tmp_path / "set")
    assert settings.layouts is False
    eng = Engine(dataclasses.replace(tmp_settings, layouts=False))
    try:
        run_id = eng.start("a todo app")
        assert _pending(eng, run_id)["layouts"] == []
        assert auto_approve(eng, run_id).summary.status == "delivered"
        assert eng.state(run_id).values["spec_approval"].get("wireframe") is None
        assert _events(eng, run_id, "layout_picked") == []
    finally:
        eng.close()


def test_spec_answer_model() -> None:
    SpecAnswer.model_validate({"decision": "approve", "layout": "A"})
    SpecAnswer.model_validate({"decision": "approve"})
    SpecAnswer.model_validate({"decision": "adjust", "layout": "A", "adjust": "x" * 300})
    SpecAnswer.model_validate({"decision": "reject"})
    with pytest.raises(ValidationError):
        SpecAnswer.model_validate({"decision": "adjust", "layout": "A"})


# --- adjust ---


def test_adjust_goes_back_to_layouts_and_puts_the_adjusted_one_first(engine: Engine) -> None:
    run_id = engine.start("a todo app")
    before = _pending(engine, run_id)["layouts"]
    stages_before = len(engine.record.stages(run_id))
    view = _adjust(engine, run_id, "Side by side", "put the button first")
    assert view.waiting_for == "spec"
    # one call, role layouts:a1, with the picked layout and the instruction as data
    assert _roles(engine, run_id) == ["shape", "overview", "layouts", "layouts:a1"]
    (call,) = engine.models.calls_for("layouts:a1")  # type: ignore[attr-defined]
    assert call.slot == "light"
    assert call.messages[0].content == wireframe.LAYOUT_ADJUST
    picked = wireframe.parse({k: v for k, v in before[1].items() if k != "svg"})
    assert picked is not None
    human = str(call.messages[1].content)
    assert "<layout>\n" + wireframe.describe(picked) + "\n</layout>" in human
    assert "<instruction>\nput the button first\n</instruction>" in human
    # the adjusted layout first, with the name and rank of the one it came from
    pending = _pending(engine, run_id)
    names = [x["name"] for x in pending["layouts"]]
    assert names == ["Side by side", "Stacked", "List first"]
    first = pending["layouts"][0]
    assert first["adjusted"] is True and first["origin_rank"] == 2
    assert [b["label"] for b in first["boxes"]] == [b["label"] for b in ADJUSTED_LAYOUT["boxes"]]
    assert pending["layouts"][1:] == before[:1] + before[2:]
    assert pending["adjusts_left"] == 2
    # no approval, no edited text; two stage rows (layouts, approve_spec)
    values = engine.state(run_id).values
    assert "spec_approval" not in values and values.get("adjust_request") is None
    assert values["adjusts"] == 1
    assert not engine.record.has_approval(run_id, "spec", "approve")
    assert engine.record.has_approval(run_id, "spec", "adjust")
    new_rows = [s.stage for s in engine.record.stages(run_id)][stages_before:]
    assert sorted(new_rows) == ["approve_spec", "layouts"]
    # then approve the adjusted one
    view = engine.answer(run_id, "spec", {"decision": "approve", "layout": "Side by side"}, "t")
    assert view.waiting_for == "result"
    assert engine.state(run_id).values["plan"]["wireframe"]["adjusted"] is True
    assert _events(engine, run_id, "layout_picked") == [
        {"name": "Side by side", "origin_rank": 2, "adjusted": True, "adjusts": 1}
    ]


def test_a_failed_adjust_leaves_the_layouts_and_still_counts(engine: Engine) -> None:
    run_id = engine.start("a todo app")
    before = _pending(engine, run_id)["layouts"]
    engine.models._replies["layouts:a1"] = say("no tool call")  # type: ignore[attr-defined]
    _adjust(engine, run_id, "Stacked")
    pending = _pending(engine, run_id)
    assert pending["layouts"] == before and pending["adjusts_left"] == 2
    assert _events(engine, run_id, "layouts_failed") == [{"reason": "StructuredOutputError"}]


# --- the fourth adjust ---


@pytest.fixture
def client(engine: Engine) -> TestClient:
    app = api.create_app(engine, engine.record, TOKEN, graph.graph_description(), poll_seconds=0.05)
    return TestClient(app)


def _wait_spec(client: TestClient, run_id: str) -> dict[str, Any]:
    deadline = time.monotonic() + WAIT_SECONDS
    while True:
        view = client.get(f"/runs/{run_id}", headers=AUTH).json()
        if view["waiting_for"] == "spec" and view["summary"]["status"] == "waiting":
            return view
        assert time.monotonic() < deadline, "timed out"
        time.sleep(0.05)


def _post(client: TestClient, run_id: str, answer: dict[str, Any]) -> Any:
    return client.post(
        f"/runs/{run_id}/answer", headers=AUTH, json={"kind": "spec", "answer": answer}
    )


def test_the_fourth_adjust_is_refused_with_409_before_anything_runs(
    client: TestClient, engine: Engine
) -> None:
    resp = client.post("/runs", headers=AUTH, json={"idea": "a todo app"})
    run_id = resp.json()["run_id"]
    view = _wait_spec(client, run_id)
    for n in range(1, 4):
        resp = _post(client, run_id, {"decision": "adjust", "layout": "Stacked", "adjust": "x"})
        assert resp.status_code == 202
        view = _wait_spec(client, run_id)
        # wait until the adjust has gone round (the payload shows it)
        deadline = time.monotonic() + WAIT_SECONDS
        while view["pending"]["adjusts_left"] != 3 - n:
            assert time.monotonic() < deadline
            time.sleep(0.05)
            view = _wait_spec(client, run_id)
    assert view["pending"]["adjusts_left"] == 0
    rows, events = len(engine.record.stages(run_id)), len(engine.record.events_after(0, run_id))
    resp = _post(client, run_id, {"decision": "adjust", "layout": "Stacked", "adjust": "x"})
    assert resp.status_code == 409
    assert resp.json() == {"detail": {"error": "adjust limit reached"}}
    assert len(engine.record.stages(run_id)) == rows
    assert len(engine.record.events_after(0, run_id)) == events
    assert _roles(engine, run_id) == [
        "shape",
        "overview",
        "layouts",
        "layouts:a1",
        "layouts:a2",
        "layouts:a3",
    ]
    # an unknown name is 422 through the API, naming the field only
    resp = _post(client, run_id, {"decision": "approve", "layout": "CANARY-w3-name"})
    assert resp.status_code == 422
    assert resp.json() == {"detail": {"error": "invalid answer", "fields": ["layout"]}}
    # approving still works
    assert _post(client, run_id, {"decision": "approve", "layout": "Stacked"}).status_code == 202


def test_adjust_limit_in_the_runner(engine: Engine) -> None:
    run_id = engine.start("a todo app")
    for _ in range(3):
        _adjust(engine, run_id, "Stacked")
    with pytest.raises(AdjustLimitError):
        _adjust(engine, run_id, "Stacked")
    assert engine.view(run_id).waiting_for == "spec"


# --- a kill during an adjust ---


class _Kill(BaseException):
    """Stands in for SIGKILL: no engine code catches a BaseException that is not its own."""


def test_a_kill_during_an_adjust_does_not_repeat_a_finished_call(
    tmp_settings: Settings, monkeypatch: pytest.MonkeyPatch
) -> None:
    first = Engine(tmp_settings)
    run_id = first.start("a todo app")
    real = nodes.spec_payload
    killed: list[bool] = []

    def kill_once(state: Any) -> dict[str, Any]:
        # The adjust's `layouts` stage has finished (and its call); the process dies as
        # `approve_spec` starts again.
        if state.get("adjusts") == 1 and not killed:
            killed.append(True)
            raise _Kill()
        return real(state)

    monkeypatch.setattr(nodes, "spec_payload", kill_once)
    with pytest.raises(_Kill):
        _adjust(first, run_id, "List first")
    first.close()
    assert killed == [True]

    second = Engine(tmp_settings)  # a new process: its own scripted models
    try:
        view = second.resume(run_id)
        assert view.waiting_for == "spec"
        assert _roles(second, run_id) == ["shape", "overview", "layouts", "layouts:a1"]
        assert second.models.calls_for("layouts:a1") == []  # type: ignore[attr-defined]
        pending = _pending(second, run_id)
        assert pending["layouts"][0]["name"] == "List first"
        assert pending["layouts"][0]["adjusted"] is True
        assert pending["adjusts_left"] == 2
    finally:
        second.close()


# --- layout_picked once per answer ---


def test_layout_picked_is_recorded_once_per_answer(engine: Engine) -> None:
    run_id = engine.start("a todo app")
    state = dict(engine.state(run_id).values)
    answer = SpecAnswer(decision="approve", layout="Stacked")
    # the node's code after the interrupt runs again after a kill: one event per answer
    nodes._picked(state, engine.ctx, answer, "iid-1")  # type: ignore[arg-type]
    nodes._picked(state, engine.ctx, answer, "iid-1")  # type: ignore[arg-type]
    assert len(_events(engine, run_id, "layout_picked")) == 1
    nodes._picked(state, engine.ctx, answer, "iid-2")  # type: ignore[arg-type]
    assert len(_events(engine, run_id, "layout_picked")) == 2
    # reject and adjust pick nothing
    for other in (
        SpecAnswer(decision="reject"),
        SpecAnswer(decision="adjust", layout="Stacked", adjust="x"),
    ):
        assert nodes._picked(state, engine.ctx, other, "iid-3") is None  # type: ignore[arg-type]
    assert len(_events(engine, run_id, "layout_picked")) == 2
