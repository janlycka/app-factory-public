"""T2: the answer (ADR-019 section 2.2). Approve with the shaped target, an outside builder
and the flag stores `spec_approval.target`, one `target_chosen` event and `plan.target`;
`native` on a phone spec is 422 `builder`; another target is 422 `target` saying "start a
new idea with the other target"; an unavailable target is 422 `target`; `target` on reject
or adjust is 422; a `retarget` decision is refused; no `target` approves the shaped one;
`edited_text` naming Flutter does not change the target; an old checkpoint without
`spec_approval.target` keeps its `plan.target`."""

from pathlib import Path
from typing import Any

import pytest

from app_factory import nodes, runner
from app_factory.errors import InvalidAnswerError
from app_factory.plugs import ScriptedFlutterKit
from outside_fakes import (
    PHONE_IDEA,
    oc_phone_success,
    phone_approve,
    phone_engine,
    settings_for,
    stand_in,
)


def _engine(tmp_path: Path, kit: ScriptedFlutterKit | None = None):
    fake = stand_in(tmp_path / "bin", [oc_phone_success()])
    return phone_engine(settings_for(tmp_path, fake.program), kit=kit)


def _events(engine: Any, run_id: str, kind: str) -> list[dict[str, Any]]:
    return [e.data for e in engine.record.events_after(0, run_id) if e.type == kind]


def test_approve_a_phone_app_stores_the_target(tmp_path: Path) -> None:
    engine = _engine(tmp_path)
    try:
        run_id = engine.start(PHONE_IDEA)
        view = engine.answer(run_id, "spec", phone_approve(), "t")
        assert view.waiting_for == "result"
        values = engine.state(run_id).values
        assert values["spec_approval"]["target"] == "flutter-android"
        assert values["plan"]["target"] == "flutter-android"
        assert values["plan"]["builder"] == "opencode"
        assert _events(engine, run_id, "target_chosen") == [{"target": "flutter-android"}]
        assert engine.record.plan_facts(run_id)["target"] == "flutter-android"  # type: ignore[index]
    finally:
        engine.close()


@pytest.mark.parametrize(
    ("answer", "field"),
    [
        (phone_approve(builder="native", builder_warning_shown=None), "builder"),
        ({**phone_approve(), "builder": None, "builder_warning_shown": None}, "builder"),
        (phone_approve(target="web-small"), "target"),
        ({"decision": "reject", "target": "flutter-android"}, "target"),
        ({"decision": "reject", "target": "web-small"}, "target"),
        (
            {"decision": "adjust", "layout": "x", "adjust": "more", "target": "web-small"},
            "target",
        ),
        ({"decision": "retarget", "target": "web-small"}, "decision"),
        (phone_approve(target="ios"), "target"),
    ],
)
def test_refused_answers_name_their_field(
    tmp_path: Path, answer: dict[str, Any], field: str
) -> None:
    engine = _engine(tmp_path)
    try:
        run_id = engine.start(PHONE_IDEA)
        with pytest.raises(InvalidAnswerError) as exc:
            engine.answer(run_id, "spec", answer, "t")
        assert field in exc.value.fields
        assert engine.view(run_id).waiting_for == "spec"
        assert _events(engine, run_id, "target_chosen") == []
    finally:
        engine.close()


def test_another_target_says_start_a_new_idea(tmp_path: Path) -> None:
    engine = _engine(tmp_path)
    try:
        run_id = engine.start(PHONE_IDEA)
        with pytest.raises(InvalidAnswerError) as exc:
            engine.answer(run_id, "spec", phone_approve(target="web-small"), "t")
        assert exc.value.fields == ["target"]
        assert "start a new idea with the other target" in str(exc.value)
        web = engine.start("a shopping list page")
        with pytest.raises(InvalidAnswerError) as exc:
            engine.answer(web, "spec", phone_approve(), "t")
        assert exc.value.fields == ["target"]
        assert "start a new idea with the other target" in str(exc.value)
    finally:
        engine.close()


def test_an_unavailable_phone_target_is_refused(tmp_path: Path) -> None:
    engine = _engine(tmp_path, ScriptedFlutterKit(missing=["Android SDK not found"]))
    try:
        run_id = engine.start(PHONE_IDEA)
        with pytest.raises(InvalidAnswerError) as exc:
            engine.answer(run_id, "spec", phone_approve(), "t")
        assert exc.value.fields == ["target"]
        with pytest.raises(InvalidAnswerError) as exc:
            engine.answer(
                run_id, "spec", {k: v for k, v in phone_approve().items() if k != "target"}, "t"
            )
        assert exc.value.fields == ["target"]
    finally:
        engine.close()


def test_no_target_approves_the_shaped_one(tmp_path: Path) -> None:
    engine = _engine(tmp_path)
    try:
        run_id = engine.start(PHONE_IDEA)
        answer = {k: v for k, v in phone_approve().items() if k != "target"}
        engine.answer(run_id, "spec", answer, "t")
        values = engine.state(run_id).values
        assert values["spec_approval"]["target"] == "flutter-android"
        assert values["plan"]["target"] == "flutter-android"
        web = engine.start("a shopping list page")
        engine.answer(web, "spec", {"decision": "approve", "criteria": ["c01", "c02", "c03"]}, "t")
        assert engine.state(web).values["spec_approval"]["target"] == "web-small"
        assert engine.state(web).values["plan"]["target"] == "web-small"
        assert _events(engine, web, "target_chosen") == [{"target": "web-small"}]
    finally:
        engine.close()


def test_edited_text_naming_flutter_does_not_change_the_target(tmp_path: Path) -> None:
    engine = _engine(tmp_path)
    try:
        web = engine.start("a shopping list page")
        answer = {
            "decision": "approve",
            "criteria": ["c01", "c02", "c03"],
            "edited_text": "A Flutter app for Android phones.",
        }
        engine.answer(web, "spec", answer, "t")
        values = engine.state(web).values
        assert values["spec"]["text"] == "A Flutter app for Android phones."
        assert values["spec_approval"]["target"] == "web-small"
        assert values["plan"]["target"] == "web-small"
        assert "criteria_tests" not in [s.stage for s in engine.record.stages(web)]
    finally:
        engine.close()


def test_an_old_checkpoint_keeps_its_plan_target(tmp_path: Path) -> None:
    """A plan made before M16 has no `spec_approval.target` and no `spec.target`."""
    old = {
        "run_id": "r-1",
        "spec": {"text": "A web page."},
        "spec_approval": {"decision": "approve"},
        "plan": {"target": "web-small", "builder": "native"},
    }
    assert nodes.plan_target(old) == "web-small"  # type: ignore[arg-type]
    # no plan target at all: the spec's text, as before
    assert nodes.plan_target({**old, "plan": {}}) == "web-small"  # type: ignore[arg-type]
    assert nodes.plan_target({**old, "plan": {}, "spec": {"text": "A Flutter app."}}) == (  # type: ignore[arg-type]
        "flutter-android"
    )


def test_check_target_on_an_old_payload(tmp_path: Path) -> None:
    """A payload from before M16 has no `target`: the spec's text decides, as before."""
    payload = {"spec": {"text": "A web page."}}
    runner.check_target(payload, {"decision": "approve"})
    with pytest.raises(InvalidAnswerError) as exc:
        runner.check_target(payload, {"decision": "approve", "target": "flutter-android"})
    assert exc.value.fields == ["target"]
