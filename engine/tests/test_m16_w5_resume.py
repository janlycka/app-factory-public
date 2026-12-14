"""W5: resume and follow-up (ADR-019 section 14). A run killed after the tests stage and
resumed builds with the state's file; a run killed during it reruns it and writes a
byte-identical file; a follow-up run of a phone app keeps its target and its app, and
writes a new file for its own criteria (carried and new)."""

import dataclasses
from pathlib import Path
from typing import Any

import pytest

from app_factory import flutter_target
from app_factory.plugs import CheckRequest, ScriptedFlutterKit
from outside_fakes import (
    PHONE_IDEA,
    oc_phone_success,
    phone_approve,
    phone_engine,
    settings_for,
    stand_in,
)


class _Kill(BaseException):
    """Stands for the engine's process dying: no handler of the engine catches it."""


@dataclasses.dataclass
class _KillOnce(ScriptedFlutterKit):
    kill_at: str = ""
    killed: bool = False

    def red_first(
        self, folder: Path, criteria: list[dict[str, Any]], settings: Any, seconds_left: float
    ) -> dict[str, str]:
        if self.kill_at == "red_first" and not self.killed:
            self.killed = True
            raise _Kill()
        return super().red_first(folder, criteria, settings, seconds_left)

    def check(self, req: CheckRequest) -> dict[str, Any]:
        if self.kill_at == "check" and not self.killed:
            self.killed = True
            raise _Kill()
        return super().check(req)


def _start(tmp_path: Path, kit: ScriptedFlutterKit) -> tuple[Any, str, Any]:
    fake = stand_in(tmp_path / "bin", [oc_phone_success()])
    settings = settings_for(tmp_path, fake.program)
    engine = phone_engine(settings, kit=kit)
    run_id = engine.start(PHONE_IDEA)
    return engine, run_id, settings


def _tests_rows(engine: Any, run_id: str) -> list[Any]:
    return [s for s in engine.record.stages(run_id) if s.stage == "criteria_tests"]


def test_killed_after_the_tests_stage_the_resume_builds_with_the_states_file(
    tmp_path: Path,
) -> None:
    kit = _KillOnce(kill_at="check")
    engine, run_id, settings = _start(tmp_path, kit)
    with pytest.raises(_Kill):
        engine.answer(run_id, "spec", phone_approve(), "t")
    engine.close()
    state_text = None
    engine = phone_engine(settings, kit=kit)
    try:
        values = engine.state(run_id).values
        state_text = values["criteria_tests"]["text"]
        ws = Path(values["workspace"])
        # edited between the kill and the resume
        (ws / flutter_target.CRITERIA_TEST).write_text("// changed by hand\n")
        view = engine.resume(run_id)
        assert view.waiting_for == "result"
        assert [s.outcome for s in _tests_rows(engine, run_id)] == ["ok"]
        assert (ws / flutter_target.CRITERIA_TEST).read_text() == state_text
        protected = engine.state(run_id).values["criteria_tests"]["protected"]
        assert all(p == protected for p in kit.protected_seen)
    finally:
        engine.close()


def test_killed_during_the_tests_stage_the_rerun_writes_the_same_bytes(tmp_path: Path) -> None:
    kit = _KillOnce(kill_at="red_first")
    engine, run_id, settings = _start(tmp_path, kit)
    with pytest.raises(_Kill):
        engine.answer(run_id, "spec", phone_approve(), "t")
    engine.close()
    engine = phone_engine(settings, kit=kit)
    try:
        view = engine.resume(run_id)
        assert view.waiting_for == "result"
        values = engine.state(run_id).values
        ws = Path(values["workspace"])
        expected = flutter_target.generate(values["plan"]["criteria"]).encode("utf-8")
        assert (ws / flutter_target.CRITERIA_TEST).read_bytes() == expected
        assert values["criteria_tests"]["text"].encode("utf-8") == expected
        # the killed attempt was closed, the rerun finished; one event
        assert [s.outcome for s in _tests_rows(engine, run_id)][-1] == "ok"
        events = [
            e for e in engine.record.events_after(0, run_id) if e.type == "criteria_tests_written"
        ]
        assert len(events) == 1
    finally:
        engine.close()


def test_a_follow_up_keeps_its_target_and_app_and_writes_its_own_file(tmp_path: Path) -> None:
    kit = ScriptedFlutterKit()
    engine, run_id, _ = _start(tmp_path, kit)
    try:
        engine.answer(run_id, "spec", phone_approve(), "t")
        engine.answer(run_id, "result", {"decision": "accept"}, "t")
        first = engine.state(run_id).values
        ws = Path(first["workspace"])
        pubspec = (ws / "pubspec.yaml").read_bytes()
        app_id = engine.record.app_of(run_id)
        assert app_id is not None
        kit.calls.clear()
        follow = engine.start_follow_up(app_id, "a clear button for the log", "feature")
        pending = engine.view(follow).pending or {}
        assert pending["target"] == "flutter-android"
        ids = [c["id"] for c in pending["spec"]["criteria"]]
        assert ids[:3] == ["c01", "c02", "c03"] and len(ids) > 3
        view = engine.answer(follow, "spec", phone_approve(criteria_ids=tuple(ids)), "t")
        assert view.waiting_for == "result"
        values = engine.state(follow).values
        assert Path(values["workspace"]) == ws
        assert values["plan"]["target"] == "flutter-android"
        assert ("prepare", ws) not in kit.calls
        assert (ws / "pubspec.yaml").read_bytes() == pubspec
        assert values["criteria_tests"]["ids"] == ids
        text = flutter_target.generate(values["plan"]["criteria"])
        assert values["criteria_tests"]["text"] == text
        assert text != first["criteria_tests"]["text"]
        assert (ws / flutter_target.CRITERIA_TEST).read_text() == text
        done = engine.answer(follow, "result", {"decision": "accept"}, "t")
        assert done.summary.status == "delivered"
    finally:
        engine.close()
