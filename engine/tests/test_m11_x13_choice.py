"""X13: the builder choice through the API, with the real pieces on both sides (ADR-017
sections 2.2 to 2.4).

Approve with `builder: "opencode"` and `builder_warning_shown: true` stores the builder
and the warning text in `spec_approval`, one `builder_chosen` event, `plan.builder`, and
the build runs the stand-in. Refused with 422 `builder`: an unknown name, an unavailable
builder (since M16 a spec naming Flutter is a target question, ADR-019 section 2.2).
Refused with 422: an outside builder
without `builder_warning_shown: true`, `builder` on reject or adjust. No `builder` builds
with `native`; an old checkpoint without `plan.builder` builds with `native`; a resumed run
keeps its builder."""

import dataclasses
import json
import time
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient

from app_factory import api, graph, nodes, outside_builder, runner
from app_factory.errors import InvalidAnswerError
from app_factory.runner import Engine
from outside_fakes import (
    APPROVE,
    StandIn,
    approve,
    engine_for,
    oc_success,
    settings_for,
    stand_in,
)

TOKEN = "x13-test-token-0123456789abcdef"
AUTH = {"Authorization": f"Bearer {TOKEN}"}


@pytest.fixture
def fake(tmp_path: Path) -> StandIn:
    return stand_in(tmp_path / "bin", [oc_success()])


@pytest.fixture
def engine(tmp_path: Path, fake: StandIn) -> Iterator[Engine]:
    # Claude Code points at a file that does not exist: offered, but not available.
    settings = settings_for(
        tmp_path, fake.program, claude_code_bin=str(tmp_path / "bin" / "no-such-claude")
    )
    eng = engine_for(settings)
    yield eng
    eng.close()


def _values(engine: Engine, run_id: str) -> dict[str, Any]:
    return dict(engine.state(run_id).values)


def _client(engine: Engine) -> TestClient:
    app = api.create_app(engine, engine.record, TOKEN, graph.graph_description(), poll_seconds=0.05)
    return TestClient(app)


def _wait_spec(client: TestClient, run_id: str) -> dict[str, Any]:
    deadline = time.monotonic() + 20
    while True:
        view = client.get(f"/runs/{run_id}", headers=AUTH).json()
        if view["waiting_for"] == "spec" and view["summary"]["status"] == "waiting":
            return view
        assert time.monotonic() < deadline
        time.sleep(0.05)


def _answer(client: TestClient, run_id: str, answer: dict[str, Any]) -> Any:
    return client.post(
        f"/runs/{run_id}/answer", headers=AUTH, json={"kind": "spec", "answer": answer}
    )


def _wait_result(client: TestClient, run_id: str) -> dict[str, Any]:
    deadline = time.monotonic() + 60
    while True:
        view = client.get(f"/runs/{run_id}", headers=AUTH).json()
        if view["summary"]["status"] in ("stopped", "failed", "done"):
            return view
        if view["waiting_for"] == "result" and view["summary"]["status"] == "waiting":
            return view
        assert time.monotonic() < deadline
        time.sleep(0.05)


def _events(engine: Engine, run_id: str, kind: str) -> list[dict[str, Any]]:
    return [e.data for e in engine.record.events_after(0, run_id, 5000) if e.type == kind]


# --- the happy path, through the API ---


def test_the_payload_offers_the_builders(engine: Engine) -> None:
    client = _client(engine)
    run_id = client.post("/runs", headers=AUTH, json={"idea": "a list"}).json()["run_id"]
    pending = _wait_spec(client, run_id)["pending"]
    by_name = {b["name"]: b for b in pending["builders"]}
    assert list(by_name) == ["native", "opencode", "claude-code"]
    assert by_name["native"]["available"] is True and by_name["native"]["warning"] is None
    assert by_name["opencode"]["available"] is True
    assert by_name["opencode"]["warning"] == outside_builder.WARNING
    assert by_name["claude-code"]["available"] is False
    assert pending["builder_default"] == "native"


def test_approve_with_opencode_builds_with_the_stand_in(engine: Engine, fake: StandIn) -> None:
    client = _client(engine)
    run_id = client.post("/runs", headers=AUTH, json={"idea": "a list"}).json()["run_id"]
    _wait_spec(client, run_id)
    resp = _answer(client, run_id, approve("opencode"))
    assert resp.status_code in (200, 202)
    view = _wait_result(client, run_id)
    assert view["waiting_for"] == "result"
    values = _values(engine, run_id)
    assert values["spec_approval"]["builder"] == "opencode"
    assert values["spec_approval"]["builder_warning"] == outside_builder.WARNING
    assert values["plan"]["builder"] == "opencode"
    chosen = _events(engine, run_id, "builder_chosen")
    assert len(chosen) == 1
    assert chosen[0] == {"builder": "opencode", "warning": True}
    assert fake.count >= 1
    assert values["builds"][-1]["outside"]["builder"] == "opencode"


# --- refusals, through the API ---


@pytest.mark.parametrize(
    "answer, field",
    [
        ({**APPROVE, "builder": "codex", "builder_warning_shown": True}, "builder"),
        (approve("claude-code"), "builder"),  # offered, not available
        ({**APPROVE, "builder": "opencode"}, "builder_warning_shown"),
        (
            {**APPROVE, "builder": "opencode", "builder_warning_shown": False},
            "builder_warning_shown",
        ),
        ({"decision": "reject", "builder": "opencode"}, "builder"),
        ({"decision": "reject", "builder_warning_shown": True}, "builder_warning_shown"),
        (
            {"decision": "adjust", "layout": "x", "adjust": "more", "builder": "native"},
            "builder",
        ),
        # M16 (ADR-019 section 2.2): `edited_text` naming Flutter no longer refuses an
        # outside builder; it never changes the target (test_m16_t2_answer.py).
    ],
)
def test_refused_answers_are_422_naming_the_field(
    engine: Engine, fake: StandIn, answer: dict[str, Any], field: str
) -> None:
    client = _client(engine)
    run_id = client.post("/runs", headers=AUTH, json={"idea": "a list"}).json()["run_id"]
    _wait_spec(client, run_id)
    resp = _answer(client, run_id, answer)
    assert resp.status_code == 422
    assert field in json.dumps(resp.json())
    view = client.get(f"/runs/{run_id}", headers=AUTH).json()
    assert view["waiting_for"] == "spec"  # nothing ran
    assert fake.count == 0


def test_a_missing_program_at_the_answer_is_422(engine: Engine, fake: StandIn) -> None:
    """Offered when the payload was built, gone when the answer comes (section 2.3)."""
    run_id = engine.start("a list")
    fake.program.unlink()
    with pytest.raises(InvalidAnswerError) as exc:
        engine.answer(run_id, "spec", approve("opencode"), "t")
    assert exc.value.fields == ["builder"]
    assert engine.view(run_id).waiting_for == "spec"


def test_a_spec_naming_flutter_no_longer_decides_the_builder(tmp_path: Path) -> None:
    """M16 (ADR-019 section 2.2) turned this round: the spec's text no longer refuses an
    outside builder; the payload's `target` decides, through `check_target` (a phone app
    needs an outside builder; another target than the shaped one is refused)."""
    settings = settings_for(tmp_path, stand_in(tmp_path / "bin", [oc_success()]).program)
    payload = {
        "spec": {"text": "A Flutter app."},
        "builders": [{"name": "opencode", "available": True, "warning": outside_builder.WARNING}],
    }
    answer = {"decision": "approve", "builder": "opencode", "builder_warning_shown": True}
    runner.check_builder(payload, answer, settings)
    runner.check_builder({**payload, "spec": {"text": "A web page."}}, answer, settings)
    runner.check_builder(payload, {"decision": "approve", "builder": "native"}, settings)
    runner.check_builder(payload, {"decision": "reject"}, settings)
    # an old payload (no `target`) naming Flutter: a phone app, which this payload does
    # not offer as available
    with pytest.raises(InvalidAnswerError) as exc:
        runner.check_target(payload, answer)
    assert exc.value.fields == ["target"]


def test_an_old_payload_without_builders_refuses_an_outside_builder(tmp_path: Path) -> None:
    settings = settings_for(tmp_path, stand_in(tmp_path / "bin", [oc_success()]).program)
    answer = {"decision": "approve", "builder": "opencode", "builder_warning_shown": True}
    with pytest.raises(InvalidAnswerError):
        runner.check_builder({"spec": {"text": "A web page."}}, answer, settings)


# --- native, old checkpoints, resume ---


def _native_engine(engine: Engine) -> Engine:
    """An engine on the same settings whose scripted models can build with `native` (the
    `criteria` scenario proposes c01-c03 too). Built after any `STAGES` patch, since the
    graph reads `STAGES` when it is built."""
    engine.close()
    return Engine(dataclasses.replace(engine.settings, scenario="criteria"))


def test_no_builder_builds_with_native(engine: Engine, fake: StandIn) -> None:
    eng = _native_engine(engine)
    try:
        run_id = eng.start("a list")
        view = eng.answer(run_id, "spec", dict(APPROVE), "t")
        assert view.waiting_for == "result"
        values = _values(eng, run_id)
        assert values["spec_approval"]["builder"] == "native"
        assert values["spec_approval"]["builder_warning"] is None
        assert values["plan"]["builder"] == "native"
        assert "outside" not in values["builds"][-1]
        assert fake.count == 0
    finally:
        eng.close()


def test_an_old_checkpoint_without_plan_builder_builds_with_native(
    engine: Engine, fake: StandIn, monkeypatch: pytest.MonkeyPatch
) -> None:
    real_plan = nodes.STAGES["plan"]

    def old_plan(state: Any, ctx: Any, at: Any = None) -> tuple[dict[str, Any], str]:
        update, outcome = real_plan(state, ctx, at)
        plan = {k: v for k, v in update["plan"].items() if k != "builder"}
        return {**update, "plan": plan}, outcome

    monkeypatch.setitem(nodes.STAGES, "plan", old_plan)
    eng = _native_engine(engine)
    try:
        run_id = eng.start("a list")
        view = eng.answer(run_id, "spec", approve("opencode"), "t")
        assert view.waiting_for == "result"
        values = _values(eng, run_id)
        assert values["spec_approval"]["builder"] == "opencode"
        assert "builder" not in values["plan"]
        assert "outside" not in values["builds"][-1]
        assert fake.count == 0
    finally:
        eng.close()


class _Kill(BaseException):
    """The engine process dying as the build starts."""


def test_a_resumed_run_keeps_its_builder(
    engine: Engine, fake: StandIn, monkeypatch: pytest.MonkeyPatch
) -> None:
    real_build = nodes.STAGES["build"]
    killed: list[bool] = []

    def kill_once(state: Any, ctx: Any, at: Any = None) -> tuple[dict[str, Any], str]:
        if not killed:
            killed.append(True)
            raise _Kill()
        return real_build(state, ctx, at)

    monkeypatch.setitem(nodes.STAGES, "build", kill_once)
    settings = engine.settings
    engine.close()
    first = engine_for(settings)
    try:
        run_id = first.start("a list")
        with pytest.raises(_Kill):
            first.answer(run_id, "spec", approve("opencode"), "t")
        assert fake.count == 0
    finally:
        first.close()

    second = engine_for(settings)  # a new process
    try:
        view = second.resume(run_id)
        assert view.waiting_for == "result"
        values = _values(second, run_id)
        assert values["plan"]["builder"] == "opencode"
        assert values["builds"][-1]["outside"]["builder"] == "opencode"
        assert fake.count >= 1
        assert len(_events(second, run_id, "builder_chosen")) == 1
    finally:
        second.close()
