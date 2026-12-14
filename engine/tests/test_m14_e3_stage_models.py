"""E3 (ADR-018 section 3): a model per stage. `GET /settings/stages` without a file;
`PUT` with exactly the four keys (422 names the fields), written atomically with mode
0600; a bad file answers 422 and refuses a run's start; every run-creating path (typed,
idea, follow-up, request) stores `stage_tiers`; build `cheap` books the build's calls as
`scripted-light`, shape `best` books shape's as `scripted-builder`; all `balanced` and a run
without tiers use the base provider object itself; a resumed run keeps its stored tiers;
all `balanced` stores NULL; an evaluation C engine-arm run stores NULL and uses the base
provider; with a bad file an auto-start poll starts nothing and appends one
`autostart_refused` event, a second poll none; every call is still booked and an unknown
cost stays unknown (hard rule 7). Offline: the scripted model."""

import dataclasses
import json
import stat
from collections.abc import Iterator
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient

from app_factory import api, eval_c, graph, nodes, runner, scenarios, stage_models
from app_factory.config import IdeasSettings, Settings
from app_factory.errors import SettingsError
from app_factory.eval_c import Overrides
from app_factory.eval_cases import Case
from app_factory.plugs import TableChecker
from app_factory.runner import Engine, auto_approve
from app_factory.scripted import Reply, ScriptedModels, call, say, structured
from app_factory.state import ReviewReply
from apps_helpers import deliver_new, harness, join
from requests_fixtures import bug, publish

TOKEN = "m14-e3-test-token"
AUTH = {"Authorization": f"Bearer {TOKEN}"}
BALANCED = {"shape": "balanced", "build": "balanced", "review": "balanced", "learn": "balanced"}


def _tiers(**changed: str) -> dict[str, str]:
    return {**BALANCED, **changed}


def _write(settings: Settings, data: Any) -> None:
    settings.stage_models_path.parent.mkdir(parents=True, exist_ok=True)
    text = data if isinstance(data, str) else json.dumps(data)
    settings.stage_models_path.write_text(text)


@pytest.fixture
def engine(tmp_settings: Settings) -> Iterator[Engine]:
    e = Engine(tmp_settings)
    yield e
    join(e)
    e.close()


def _client(engine: Engine) -> TestClient:
    return TestClient(api.create_app(engine, engine.record, TOKEN, graph.graph_description()))


def _approve(engine: Engine, run_id: str) -> None:
    pending = engine.view(run_id).pending or {}
    answer = {
        "decision": "approve",
        "overrides": runner.proposed_overrides(pending),
        "criteria": runner.proposed_criteria(pending),
    }
    engine.answer(run_id, "spec", answer, "api")


def _booked(engine: Engine, run_id: str, stage: str) -> set[str]:
    return {c["model_id"] for c in engine.record.model_calls(run_id) if c["stage"] == stage}


# --- the setting, through the API ---


def test_get_without_a_file_gives_balanced_and_the_models_each_tier_means(engine: Engine) -> None:
    body = _client(engine).get("/settings/stages", headers=AUTH).json()
    assert body["stages"] == BALANCED and body["source"] == "default"
    light, builder = "scripted-light", "scripted-builder"
    assert body["models"] == {
        "shape": {"cheap": light, "balanced": light, "best": builder},
        "build": {"cheap": light, "balanced": builder, "best": builder},
        "review": {"cheap": light, "balanced": light, "best": builder},
        "learn": {"cheap": light, "balanced": light, "best": builder},
    }


def test_put_writes_the_file_atomically_with_mode_0600(engine: Engine) -> None:
    client = _client(engine)
    resp = client.put("/settings/stages", headers=AUTH, json=_tiers(build="cheap"))
    assert resp.status_code == 200
    assert resp.json()["stages"] == _tiers(build="cheap")
    assert resp.json()["source"] == "settings"
    path = engine.settings.stage_models_path
    assert json.loads(path.read_text()) == _tiers(build="cheap")
    assert stat.S_IMODE(path.stat().st_mode) == 0o600
    assert [p.name for p in path.parent.glob(".stage-models.json*")] == []  # no temp left
    assert client.get("/settings/stages", headers=AUTH).json()["stages"] == _tiers(build="cheap")


@pytest.mark.parametrize(
    ("body", "named"),
    [
        ({"shape": "cheap", "build": "best", "review": "balanced"}, "learn"),
        ({**BALANCED, "review": "fastest"}, "review"),
        ({**BALANCED, "shape": None}, "shape"),
        ({**BALANCED, "builder_key": "sk-secret-value"}, "fields"),
    ],
)
def test_put_needs_exactly_the_four_keys_and_names_the_fields(
    engine: Engine, body: dict[str, Any], named: str
) -> None:
    resp = _client(engine).put("/settings/stages", headers=AUTH, json=body)
    assert resp.status_code == 422
    detail = resp.json()["detail"]
    assert detail["error"] == "invalid request"
    assert ["body", named] in [f["loc"] for f in detail["fields"]]
    assert "sk-secret-value" not in resp.text and "fastest" not in resp.text
    assert not engine.settings.stage_models_path.exists()


@pytest.mark.parametrize(
    "content",
    [
        "{not json",
        json.dumps({"shape": "cheap"}),
        json.dumps({**BALANCED, "extra": "cheap"}),
        json.dumps({**BALANCED, "build": "fastest"}),
        json.dumps(["cheap"]),
        json.dumps({**BALANCED, "pad": "x" * 5000}),
    ],
)
def test_a_bad_file_answers_422_and_refuses_a_start(engine: Engine, content: str) -> None:
    _write(engine.settings, content)
    client = _client(engine)
    resp = client.get("/settings/stages", headers=AUTH)
    assert resp.status_code == 422
    assert resp.json()["detail"]["error"] == "invalid settings"
    resp = client.post("/runs", headers=AUTH, json={"idea": "a todo app"})
    assert resp.status_code == 422
    assert engine.record.runs() == []
    with pytest.raises(SettingsError):
        engine.start("a todo app")
    assert engine.record.runs() == []


def test_the_route_is_behind_the_token(engine: Engine) -> None:
    client = _client(engine)
    assert client.get("/settings/stages").status_code == 401
    assert client.put("/settings/stages", json=BALANCED).status_code == 401


# --- applied to runs ---


def test_build_cheap_books_the_builds_calls_as_the_light_model(engine: Engine) -> None:
    stage_models.write(engine.settings, _tiers(build="cheap"))
    run_id = engine.start("a todo app")
    assert engine.record.stage_tiers(run_id) == _tiers(build="cheap")
    _approve(engine, run_id)
    assert _booked(engine, run_id, "build") == {"scripted-light"}
    assert _booked(engine, run_id, "shape") == {"scripted-light"}


def test_shape_best_books_shapes_calls_as_the_builder_model(engine: Engine) -> None:
    stage_models.write(engine.settings, _tiers(shape="best"))
    run_id = engine.start("a todo app")
    roles = {c["role"] for c in engine.record.model_calls(run_id)}
    assert {"shape", "layouts"} <= roles  # layouts belong to shape
    assert _booked(engine, run_id, "shape") == {"scripted-builder"}
    assert _booked(engine, run_id, "layouts") <= {"scripted-builder"}
    _approve(engine, run_id)
    assert _booked(engine, run_id, "build") == {"scripted-builder"}


def test_all_balanced_stores_null_and_uses_the_base_provider_itself(engine: Engine) -> None:
    stage_models.write(engine.settings, BALANCED)
    run_id = engine.start("a todo app")
    assert engine.record.stage_tiers(run_id) is None
    assert nodes._models(engine.ctx, run_id) is engine.models
    engine.settings.stage_models_path.unlink()
    other = engine.start("a stopwatch")  # no file at all
    assert nodes._models(engine.ctx, other) is engine.models
    stage_models.write(engine.settings, _tiers(review="best"))
    tiered = engine.start("a timer")
    assert nodes._models(engine.ctx, tiered) is not engine.models


def test_a_resumed_run_keeps_its_stored_tiers(engine: Engine) -> None:
    stage_models.write(engine.settings, _tiers(build="cheap"))
    run_id = engine.start("a todo app")  # waits at the spec approval
    stage_models.write(engine.settings, _tiers(build="best"))  # changed since
    _approve(engine, run_id)
    assert engine.record.stage_tiers(run_id) == _tiers(build="cheap")
    assert _booked(engine, run_id, "build") == {"scripted-light"}


def test_tiered_only_changes_the_slot() -> None:
    base = ScriptedModels({})
    wrapped = stage_models.tiered(base, _tiers(shape="best", build="cheap", learn="best"))
    assert wrapped("shape", "light").model_name == "scripted-builder"  # type: ignore[attr-defined]
    assert wrapped("layouts:a1", "light").model_name == "scripted-builder"  # type: ignore[attr-defined]
    assert wrapped("builder:r0:s3", "builder").model_name == "scripted-light"  # type: ignore[attr-defined]
    assert wrapped("reviewer:r1", "light").model_name == "scripted-light"  # type: ignore[attr-defined]
    assert wrapped("learner", "light").model_name == "scripted-builder"  # type: ignore[attr-defined]
    assert wrapped("judge", "light").model_name == "scripted-light"  # type: ignore[attr-defined]
    assert stage_models.tiered(base, None) is base
    assert stage_models.tiered(base, BALANCED) is base


def test_every_call_is_booked_and_an_unknown_cost_stays_unknown(tmp_settings: Settings) -> None:
    settings = dataclasses.replace(tmp_settings, scenario="unknown-cost")
    stage_models.write(settings, _tiers(shape="cheap", build="best"))
    engine = Engine(settings)
    try:
        run_id = engine.start("a todo app")
        assert isinstance(engine.models, ScriptedModels)
        rows = engine.record.model_calls(run_id)
        assert len(rows) == len(engine.models.calls) > 0
        assert all(r["cost_usd"] is None and r["cost_status"] == "unknown" for r in rows)
        assert engine.record.run(run_id).unknown_calls == len(rows)  # type: ignore[union-attr]
    finally:
        engine.close()


# --- every run-creating path stores the tiers ---


class Clock:
    def __init__(self) -> None:
        self.now = datetime(2026, 12, 7, 9, 0, tzinfo=UTC)

    def __call__(self) -> datetime:
        return self.now


def _phone(tmp_settings: Settings, tmp_path: Path, *, autostart: bool) -> tuple[Any, Path]:
    folder = tmp_path / "ideas"
    publish(folder, [bug(1)], ideas=1)
    settings = dataclasses.replace(
        tmp_settings, ideas=IdeasSettings(folder=folder, autostart=autostart, daily_runs=5)
    )
    h = harness(settings)
    h.engine.ideas._clock = Clock()
    h.engine.ideas.poll()  # baselines: idea-001, bug 1
    return h, folder


def test_typed_idea_follow_up_and_request_runs_store_the_tiers(
    tmp_settings: Settings, tmp_path: Path
) -> None:
    h, folder = _phone(tmp_settings, tmp_path, autostart=False)
    engine = h.engine
    try:
        stage_models.write(engine.settings, _tiers(review="cheap"))
        typed = engine.start("a todo app")
        publish(folder, [bug(1)], ideas=2)
        engine.ideas.poll()
        idea_run = engine.ideas.start("idea-002", background=False)
        assert auto_approve(engine, idea_run).summary.status == "delivered"
        app_id = engine.record.app_of(idea_run)
        assert app_id is not None
        follow = engine.start_follow_up(app_id, "add a dark mode", "feature")
        engine.answer(follow, "spec", {"decision": "reject"}, "api")
        publish(folder, [bug(1), bug(2, kind="feature", title="Laps")], ideas=2)
        engine.ideas.poll()
        (request,) = engine.record.requests_of(app_id)
        req_run = engine.start_request(app_id, int(request["request_id"]), background=False)
        for run_id in (typed, idea_run, follow, req_run):
            assert engine.record.stage_tiers(run_id) == _tiers(review="cheap"), run_id
    finally:
        join(engine)
        engine.close()


def test_a_bad_file_refuses_a_follow_up(tmp_settings: Settings) -> None:
    h = harness(tmp_settings)
    try:
        app_id, _ = deliver_new(h.engine)
        _write(h.engine.settings, "{bad")
        before = h.engine.record.runs()
        with pytest.raises(SettingsError):
            h.engine.start_follow_up(app_id, "add a dark mode", "feature")
        assert h.engine.record.runs() == before
    finally:
        join(h.engine)
        h.engine.close()


def test_with_a_bad_file_auto_start_refuses_once_and_starts_after_the_fix(
    tmp_settings: Settings, tmp_path: Path
) -> None:
    h, folder = _phone(tmp_settings, tmp_path, autostart=True)
    engine = h.engine
    try:
        _write(engine.settings, "{bad")
        publish(folder, [bug(1)], ideas=2)
        engine.ideas.poll()
        join(engine)

        def refused() -> list[Any]:
            return [
                e
                for e in engine.record.events_after(0, limit=100_000)
                if e.type == "autostart_refused"
            ]

        assert engine.record.runs() == []
        (event,) = refused()
        assert event.data == {"reason": "stage_models"}
        items = {i["idea_id"]: i for i in engine.ideas.status()["ideas"]}
        assert items["idea-002"]["state"] == "pulled" and items["idea-002"]["run_id"] is None
        engine.ideas.poll()  # the same file: no second event
        join(engine)
        assert len(refused()) == 1 and engine.record.runs() == []
        stage_models.write(engine.settings, BALANCED)
        engine.ideas.poll()
        join(engine)
        assert len(engine.record.runs()) == 1
        assert len(refused()) == 1
    finally:
        join(engine)
        engine.close()


# --- evaluation C does not see the setting ---


def _eval_replies() -> dict[str, Reply]:
    replies = scenarios.happy_replies()
    for r in range(3):
        del replies[f"builder:r{r}"]
        replies[f"reviewer:r{r}"] = structured(ReviewReply, {"findings": []})
    replies["builder:r0:s1"] = call(
        "write_file", {"path": "index.html", "content": scenarios.guard_page("eval")}
    )
    replies["builder:r0:s2"] = say("Done.\nAssumptions:\n- one page")
    return replies


def test_an_evaluation_c_engine_arm_run_stores_null_and_uses_the_base_provider(
    tmp_settings: Settings,
) -> None:
    stage_models.write(tmp_settings, _tiers(build="cheap", shape="best"))
    ds = eval_c.data_settings(tmp_settings, tmp_settings.data_dir / "evals" / "c" / "x" / "data")
    assert not ds.stage_models_path.exists()
    models = ScriptedModels(_eval_replies())
    case = Case(
        id="one-a",
        size=1,
        idea="an idea for one-a",
        criteria=[{"says": "The page has a heading", "expect": [{"visible": "h1"}]}],
    )
    run = eval_c.run_engine_arm(
        ds, case, overrides=Overrides(models=models, checker=TableChecker())
    )
    assert run["end"] == "delivered"
    engine = Engine(ds, models=models)
    try:
        assert engine.record.stage_tiers(run["run_id"]) is None
        assert nodes._models(engine.ctx, run["run_id"]) is models
        booked = {c["role"]: c["model_id"] for c in engine.record.model_calls(run["run_id"])}
        assert booked["shape"] == "scripted-light"
        assert booked["builder:r0:s1"] == "scripted-builder"
    finally:
        engine.close()


def test_an_unreadable_file_is_recorded_once_a_day_not_once_for_ever(
    tmp_settings: Settings, tmp_path: Path
) -> None:
    """Review fix 3: a file whose size and time cannot be read (a symlink loop) has no
    version; its dedupe key carries the day, so a later day records it again."""
    h, folder = _phone(tmp_settings, tmp_path, autostart=True)
    engine = h.engine
    try:
        path = engine.settings.stage_models_path
        path.parent.mkdir(parents=True, exist_ok=True)
        path.unlink(missing_ok=True)
        path.symlink_to(path)  # reading and stat both fail (ELOOP)
        publish(folder, [bug(1)], ideas=2)

        def refused() -> int:
            return sum(
                1
                for e in engine.record.events_after(0, limit=100_000)
                if e.type == "autostart_refused"
            )

        engine.ideas.poll()
        engine.ideas.poll()
        join(engine)
        assert refused() == 1 and engine.record.runs() == []
        engine.ideas._clock.now += timedelta(days=1)
        engine.ideas.poll()
        join(engine)
        assert refused() == 2 and engine.record.runs() == []
    finally:
        join(engine)
        engine.close()
