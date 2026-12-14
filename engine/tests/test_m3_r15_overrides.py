"""M3 R15: the spec may override a rule (ADR-006, question 33 option a).

Shape gets the approved taste rules as a data block and may propose overrides; code keeps
only approved taste-rule ids, with the rule's own principle. At the spec approval the user
keeps or removes them (`overrides`, required on approve while some are proposed; only
proposed ids, no duplicates; reject ignores it). Plan applies an accepted override only if
the rule is still usable, still taste and its principle unchanged, and records
`plan.overridden`. Review counts findings that cite an overridden rule as `overridden`.
Scenario `override`: shape proposes `demo-001`, `nope-999` (unknown) and `demo-007`
(house), and the reviewer cites `demo-001` in round 0."""

import dataclasses
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pytest

from app_factory import cli, nodes, rulebook, scenarios
from app_factory.config import Settings
from app_factory.errors import InvalidAnswerError
from app_factory.plugs import BuildRequest
from app_factory.runner import Engine
from app_factory.scripted import ScriptedModels, structured
from app_factory.state import ShapeReply, SpecAnswer
from proc import run_id_of

DEMO_001 = "A page says what it is for in a visible heading at the top."
WHY = "The idea asks for a bare page with no heading."
PROPOSED = [{"rule_id": "demo-001", "principle": DEMO_001, "why": WHY}]


@pytest.fixture
def settings(tmp_settings: Settings) -> Settings:
    return dataclasses.replace(tmp_settings, scenario="override")


@pytest.fixture
def engine(settings: Settings) -> Iterator[Engine]:
    engine = Engine(settings)
    yield engine
    engine.close()


def _values(engine: Engine, run_id: str) -> dict[str, Any]:
    return dict(engine.state(run_id).values)


def _rule_file(engine: Engine, rule_id: str) -> Path:
    return engine.settings.rulebook_dir / f"{rule_id}.md"


# --- shape ---


def test_shape_stores_only_approved_taste_rules_with_their_own_principle(
    engine: Engine,
) -> None:
    run_id = engine.start("a bare page, no heading")
    view = engine.view(run_id)
    assert view.waiting_for == "spec"
    assert view.pending is not None
    assert view.pending["spec"]["overrides"] == PROPOSED  # nope-999 and demo-007 dropped
    assert _values(engine, run_id)["spec"]["overrides"] == PROPOSED


def test_shape_drops_unusable_duplicate_and_house_ids_and_the_models_principle(
    settings: Settings,
) -> None:
    sc = scenarios.load("override", settings.data_dir)
    assert isinstance(sc.models, ScriptedModels)
    sc.models._replies["shape"] = structured(
        ShapeReply,
        {
            "title": "t",
            "text": "A one-page web app.",
            "overrides": [
                {"rule_id": "demo-002", "why": "first", "principle": "the model's own"},
                {"rule_id": "demo-002", "why": "duplicate"},
                {"rule_id": "demo-009", "why": "proposed rule"},
                {"rule_id": "demo-010", "why": "retired rule"},
                {"rule_id": "demo-008", "why": "house rule"},
                {"rule_id": "nope-999", "why": "unknown"},
            ],
        },
    )
    engine = Engine(settings, plugs=sc.plugs, models=sc.models)
    try:
        run_id = engine.start("an idea")
        principle = engine.rule("demo-002")["principle"]
        assert _values(engine, run_id)["spec"]["overrides"] == [
            {"rule_id": "demo-002", "principle": principle, "why": "first"}
        ]
    finally:
        engine.close()


def test_shape_is_shown_the_approved_taste_rules_as_a_data_block(engine: Engine) -> None:
    engine.start("a bare page")
    assert isinstance(engine.models, ScriptedModels)
    (call,) = engine.models.calls_for("shape")
    text = "\n".join(str(m.content) for m in call.messages)
    assert "<rules>" in text and "</rules>" in text
    for n in range(1, 7):
        assert f"demo-{n:03d}" in text  # the approved taste rules
    for rule_id in ("demo-007", "demo-008", "demo-009", "demo-010"):
        assert rule_id not in text  # house, proposed, retired
    assert DEMO_001 in text


def test_the_raw_model_list_is_not_part_of_a_dump() -> None:
    reply = ShapeReply.model_validate(
        {"title": "t", "text": "x", "overrides": [{"rule_id": "demo-001", "why": "w"}]}
    )
    assert "overrides" not in reply.model_dump()


def test_the_model_may_propose_at_most_ten_with_a_short_why() -> None:
    many = [{"rule_id": f"demo-{n:03d}", "why": "w"} for n in range(11)]
    with pytest.raises(ValueError):
        ShapeReply.model_validate({"title": "t", "text": "x", "overrides": many})
    with pytest.raises(ValueError):
        ShapeReply.model_validate(
            {"title": "t", "text": "x", "overrides": [{"rule_id": "demo-001", "why": "w" * 201}]}
        )


# --- the spec approval ---


@pytest.mark.parametrize(
    "answer",
    [
        {"decision": "approve"},
        {"decision": "approve", "overrides": ["nope-999"]},
        {"decision": "approve", "overrides": ["demo-007"]},  # proposed by the model, dropped
        {"decision": "approve", "overrides": ["demo-001", "demo-001"]},
    ],
)
def test_a_bad_overrides_answer_is_refused_and_the_run_keeps_waiting(
    engine: Engine, answer: dict[str, Any]
) -> None:
    run_id = engine.start("a bare page")
    with pytest.raises(InvalidAnswerError) as exc:
        engine.answer(run_id, "spec", answer, "t")
    assert exc.value.fields == ["overrides"]
    view = engine.view(run_id)
    assert view.waiting_for == "spec" and view.summary.status == "waiting"


def test_without_proposed_overrides_a_missing_list_means_none(tmp_settings: Settings) -> None:
    engine = Engine(tmp_settings)  # happy: proposes nothing
    try:
        run_id = engine.start("a todo app")
        assert engine.view(run_id).pending["spec"]["overrides"] == []  # type: ignore[index]
        engine.answer(run_id, "spec", {"decision": "approve"}, "t")
        values = _values(engine, run_id)
        assert values["spec_approval"]["overrides"] == []
        assert values["plan"]["overridden"] == []
    finally:
        engine.close()


def test_an_id_given_with_none_proposed_is_refused(tmp_settings: Settings) -> None:
    engine = Engine(tmp_settings)
    try:
        run_id = engine.start("a todo app")
        with pytest.raises(InvalidAnswerError):
            engine.answer(run_id, "spec", {"decision": "approve", "overrides": ["demo-001"]}, "t")
    finally:
        engine.close()


def test_the_answer_shape_is_checked_by_the_model() -> None:
    assert SpecAnswer(decision="approve").overrides is None
    with pytest.raises(ValueError):
        SpecAnswer.model_validate({"decision": "approve", "overrides": "demo-001"})


def test_reject_ignores_the_list(engine: Engine) -> None:
    run_id = engine.start("a bare page")
    view = engine.answer(run_id, "spec", {"decision": "reject", "overrides": ["nope"]}, "t")
    assert view.summary.stop_reason == "spec-rejected"
    assert _values(engine, run_id)["spec_approval"]["overrides"] == []


# --- accepted / removed, end to end ---


def test_accepting_drops_the_finding_counts_it_and_skips_the_fix_round(engine: Engine) -> None:
    before = _rule_file(engine, "demo-001").read_bytes()
    run_id = engine.start("a bare page")
    view = engine.answer(run_id, "spec", {"decision": "approve", "overrides": ["demo-001"]}, "t")
    assert view.waiting_for == "result"
    values = _values(engine, run_id)
    assert values["spec_approval"]["overrides"] == PROPOSED
    assert values["plan"]["overridden"] == PROPOSED
    assert "demo-001" not in [r["id"] for r in values["plan"]["rules"]]
    assert [(r["findings"], r["dropped"], r["overridden"]) for r in values["reviews"]] == [
        ([], 0, 1)
    ]
    assert view.pending is not None and view.pending["overridden"] == PROPOSED
    # the reviewer was not shown the rule
    assert isinstance(engine.models, ScriptedModels)
    (call,) = engine.models.calls_for("reviewer:r0")
    assert "demo-001" not in "\n".join(str(m.content) for m in call.messages)
    # the rule itself never changes
    assert engine.rule("demo-001")["status"] == "approved"
    assert _rule_file(engine, "demo-001").read_bytes() == before


def test_removing_it_keeps_the_rule_and_its_fix_round(engine: Engine) -> None:
    run_id = engine.start("a bare page")
    view = engine.answer(run_id, "spec", {"decision": "approve", "overrides": []}, "t")
    values = _values(engine, run_id)
    assert values["spec_approval"]["overrides"] == []
    assert values["plan"]["overridden"] == []
    assert "demo-001" in [r["id"] for r in values["plan"]["rules"]]
    assert [f["rule_id"] for f in values["reviews"][0]["findings"]] == ["demo-001"]
    assert values["reviews"][0]["overridden"] == 0
    assert len(values["reviews"]) == 2
    assert view.pending is not None and view.pending["overridden"] == []
    assert engine.rule("demo-001")["status"] == "approved"


def test_an_edited_spec_keeps_the_proposed_overrides(engine: Engine) -> None:
    run_id = engine.start("a bare page")
    engine.answer(
        run_id,
        "spec",
        {"decision": "approve", "overrides": ["demo-001"], "edited_text": "A bare page."},
        "t",
    )
    values = _values(engine, run_id)
    assert values["spec"]["text"] == "A bare page."
    assert values["spec"]["overrides"] == PROPOSED


# --- plan ---


def _plan(engine: Engine, accepted: list[dict[str, Any]]) -> dict[str, Any]:
    state: Any = {"run_id": "r-x", "spec": {"text": "x"}, "spec_approval": {"overrides": accepted}}
    update, goto = nodes.plan(state, engine.ctx)
    assert goto == "build"
    return dict(update["plan"])


def test_plan_applies_only_usable_unchanged_taste_rules(engine: Engine) -> None:
    def rec(rule_id: str, principle: str | None = None) -> dict[str, Any]:
        p = principle if principle is not None else engine.rule(rule_id)["principle"]
        return {"rule_id": rule_id, "principle": p, "why": "w"}

    plan = _plan(
        engine,
        [
            rec("demo-001"),
            rec("demo-002", "a principle that was edited since"),
            rec("demo-009"),  # proposed
            rec("demo-007"),  # house
            {"rule_id": "nope-999", "principle": "x", "why": "w"},
        ],
    )
    assert plan["overridden"] == [rec("demo-001")]
    ids = [r["id"] for r in plan["rules"]]
    assert "demo-001" not in ids
    assert {"demo-002", "demo-007"} <= set(ids)


def test_an_edited_rule_lapses_its_override(engine: Engine) -> None:
    run_id = engine.start("a bare page")
    path = _rule_file(engine, "demo-001")
    path.write_text(path.read_text().replace(DEMO_001, "Every page has a heading."))
    engine.answer(run_id, "spec", {"decision": "approve", "overrides": ["demo-001"]}, "t")
    values = _values(engine, run_id)
    assert values["spec_approval"]["overrides"] == PROPOSED
    assert values["plan"]["overridden"] == []
    assert "demo-001" in [r["id"] for r in values["plan"]["rules"]]
    assert len(values["reviews"]) == 2


def test_plan_never_reads_the_proposed_list(engine: Engine) -> None:
    state: Any = {
        "run_id": "r-x",
        "spec": {"text": "x", "overrides": PROPOSED},
        "spec_approval": {"decision": "approve", "overrides": []},
    }
    update, _ = nodes.plan(state, engine.ctx)
    assert update["plan"]["overridden"] == []


# --- resume and old checkpoints ---


@dataclasses.dataclass
class FailOnce:
    inner: Any
    failed: bool = False

    def build(self, req: BuildRequest) -> dict[str, Any]:
        if not self.failed:
            self.failed = True
            raise RuntimeError("killed")
        return dict(self.inner.build(req))


def test_resume_keeps_the_overrides(settings: Settings) -> None:
    sc = scenarios.load("override", settings.data_dir)
    sc.plugs.builder = FailOnce(sc.plugs.builder)
    engine = Engine(settings, plugs=sc.plugs, models=sc.models)
    try:
        run_id = engine.start("a bare page")
        with pytest.raises(RuntimeError):
            engine.answer(run_id, "spec", {"decision": "approve", "overrides": ["demo-001"]}, "t")
        assert engine.record.run(run_id).status == "interrupted"  # type: ignore[union-attr]
        # the rule is edited after plan: the run keeps what it fixed at plan time
        path = _rule_file(engine, "demo-001")
        path.write_text(path.read_text().replace(DEMO_001, "Every page has a heading."))
    finally:
        engine.close()
    engine = Engine(settings)
    try:
        view = engine.resume(run_id)
        assert view.waiting_for == "result"
        values = _values(engine, run_id)
        assert values["plan"]["overridden"] == PROPOSED
        assert [r["overridden"] for r in values["reviews"]] == [1]
    finally:
        engine.close()


def test_an_old_checkpoint_without_the_fields_runs(
    tmp_settings: Settings, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Shape, the spec payload and plan as they were before ADR-006: no `spec.overrides`,
    no `spec_approval.overrides` seen by plan, no `plan.overridden`."""
    real_plan = nodes.STAGES["plan"]

    def old_shape(state: Any, ctx: Any, at: Any = None) -> tuple[dict[str, Any], str]:
        return {"spec": {"title": "t", "text": "A one-page web app.", "questions": []}}, (
            "approve_spec"
        )

    def old_payload(state: Any) -> dict[str, Any]:
        return {"kind": "spec", "spec": state.get("spec", {}), "questions": []}

    def old_plan(state: Any, ctx: Any, at: Any = None) -> tuple[dict[str, Any], str]:
        approval = {k: v for k, v in state.get("spec_approval", {}).items() if k != "overrides"}
        old: Any = {**state, "spec_approval": approval}
        update, goto = real_plan(old, ctx, at)
        plan = {k: v for k, v in update["plan"].items() if k != "overridden"}
        return {**update, "plan": plan}, goto

    monkeypatch.setitem(nodes.STAGES, "shape", old_shape)
    monkeypatch.setitem(nodes.STAGES, "plan", old_plan)
    monkeypatch.setattr(nodes, "spec_payload", old_payload)
    engine = Engine(tmp_settings)
    try:
        run_id = engine.start("a todo app")
        assert "overrides" not in engine.view(run_id).pending["spec"]  # type: ignore[index]
        view = engine.answer(run_id, "spec", {"decision": "approve"}, "t")
        assert view.waiting_for == "result"
        assert view.pending is not None and view.pending["overridden"] == []
        assert "overridden" not in _values(engine, run_id)["plan"]
        view = engine.answer(run_id, "result", {"decision": "accept"}, "t")
        assert view.summary.status == "delivered"
    finally:
        engine.close()


# --- the CLI ---


@pytest.fixture
def data(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    data = tmp_path / "data"
    monkeypatch.setenv("FACTORY_DATA_DIR", str(data))
    monkeypatch.setenv("FACTORY_ENV_FILE", str(tmp_path / ".env"))
    monkeypatch.setenv("FACTORY_SCENARIO", "override")
    return data


def _started(capsys: pytest.CaptureFixture[str]) -> str:
    assert cli.main(["run", "a bare page"]) == 0
    out = capsys.readouterr().out
    return run_id_of(out)


def _state(data: Path, run_id: str) -> dict[str, Any]:
    engine = Engine(Settings.for_data_dir(data, env_file=data.parent / ".env"))
    try:
        return _values(engine, run_id)
    finally:
        engine.close()


def test_cli_overrides_flag(data: Path, capsys: pytest.CaptureFixture[str]) -> None:
    run_id = _started(capsys)
    assert cli.main(["show", run_id]) == 0
    out = capsys.readouterr().out
    assert "override proposed: demo-001" in out
    assert cli.main(["answer", run_id, "spec", "--approve"]) == cli.EXIT_REFUSED
    assert "invalid answer: overrides" in capsys.readouterr().err
    assert cli.main(["answer", run_id, "spec", "--approve", "--overrides", "demo-001"]) == 0
    capsys.readouterr()
    assert _state(data, run_id)["plan"]["overridden"] == PROPOSED
    assert cli.main(["show", run_id]) == 0
    assert "override accepted: demo-001" in capsys.readouterr().out


def test_cli_no_overrides_flag(data: Path, capsys: pytest.CaptureFixture[str]) -> None:
    run_id = _started(capsys)
    assert cli.main(["answer", run_id, "spec", "--approve", "--no-overrides"]) == 0
    capsys.readouterr()
    assert _state(data, run_id)["spec_approval"]["overrides"] == []


def test_cli_usage_errors(data: Path, capsys: pytest.CaptureFixture[str]) -> None:
    run_id = _started(capsys)
    bad = [
        ["--approve", "--overrides", ""],
        ["--approve", "--overrides", "demo-001", "--no-overrides"],
        ["--approve", "--overrides", "demo-001,,demo-002"],
    ]
    for flags in bad:
        assert cli.main(["answer", run_id, "spec", *flags]) == cli.EXIT_USAGE
    assert cli.main(["answer", run_id, "result", "--accept", "--no-overrides"]) == cli.EXIT_USAGE
    capsys.readouterr()


def test_cli_auto_approve_sends_the_proposed_ids(
    data: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    assert cli.main(["run", "a bare page", "--auto-approve"]) == 0
    out = capsys.readouterr().out
    assert "status delivered" in out
    run_id = run_id_of(out)
    values = _state(data, run_id)
    assert values["spec_approval"]["overrides"] == PROPOSED
    assert values["plan"]["overridden"] == PROPOSED


def test_snapshot_is_unchanged_by_overrides(engine: Engine) -> None:
    """`plan.rules` keeps the ADR-003 snapshot shape."""
    rules, _ = engine.rulebook.load()
    rule = next(r for r in rules if r.id == "demo-002")
    plan = _plan(engine, [])
    assert rulebook.snapshot(rule) in plan["rules"]
