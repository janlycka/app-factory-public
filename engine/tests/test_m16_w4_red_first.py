"""W4: red first (ADR-019 section 6.3). It runs in `<artifacts>/<run_id>/red-first/`
(prepared there, the generated file, `pub get --offline`), never in the workspace; a
criterion test that passes there stops the run with "criterion <id> passes on an empty
app", a load error with "the criteria tests do not compile", a criterion with no test
likewise, none of them retried; every criterion failing lets the run go on to `build`;
`red_first` records the failing ids and seconds."""

from pathlib import Path
from typing import Any

import pytest

from app_factory import flutter_target
from app_factory.plugs import ScriptedFlutterKit
from outside_fakes import (
    PHONE_IDEA,
    file_hashes,
    oc_phone_success,
    phone_approve,
    phone_engine,
    settings_for,
    stand_in,
)


def _run(tmp_path: Path, kit: ScriptedFlutterKit) -> tuple[Any, str, Any]:
    fake = stand_in(tmp_path / "bin", [oc_phone_success()])
    engine = phone_engine(settings_for(tmp_path, fake.program), kit=kit)
    run_id = engine.start(PHONE_IDEA)
    view = engine.answer(run_id, "spec", phone_approve(), "t")
    return engine, run_id, (view, fake)


def test_every_criterion_failing_goes_on_to_build(tmp_path: Path) -> None:
    kit = ScriptedFlutterKit()
    engine, run_id, (view, fake) = _run(tmp_path, kit)
    try:
        assert view.waiting_for == "result"
        red = engine.settings.artifacts_dir / run_id / "red-first"
        ws = Path(engine.state(run_id).values["workspace"])
        assert ("prepare", red) in kit.calls
        assert ("red_first", red) in kit.calls
        # the red-first folder holds the generated file and the skeleton, not the workspace
        text = engine.state(run_id).values["criteria_tests"]["text"]
        assert (red / "test" / "factory_criteria_test.dart").read_text() == text
        assert (red / "pubspec.yaml").is_file()
        assert kit.red_folders == [red]
        assert ws != red and not red.is_relative_to(ws)
        rf = engine.state(run_id).values["criteria_tests"]["red_first"]
        assert rf["failing"] == ["c01", "c02", "c03"]
        assert isinstance(rf["seconds"], float) and rf["seconds"] >= 0
        assert fake.count == 1
    finally:
        engine.close()


@pytest.mark.parametrize(
    ("kit", "reason"),
    [
        (ScriptedFlutterKit(red_passes=frozenset({"c02"})), "criterion c02 passes on an empty app"),
        (ScriptedFlutterKit(red_load_error=True), "the criteria tests do not compile"),
        (ScriptedFlutterKit(red_drop=frozenset({"c03"})), "the criteria tests do not compile"),
        (ScriptedFlutterKit(red_skip=frozenset({"c01"})), "the criteria tests do not compile"),
    ],
)
def test_red_first_failing_stops_the_run_never_retried(
    tmp_path: Path, kit: ScriptedFlutterKit, reason: str
) -> None:
    engine, run_id, (view, fake) = _run(tmp_path, kit)
    try:
        assert view.summary.status == "stopped"
        assert view.summary.stop_reason == reason
        rows = [s for s in engine.record.stages(run_id) if s.stage == "criteria_tests"]
        assert [s.outcome for s in rows] == ["failed"]
        assert kit.red_folders == [engine.settings.artifacts_dir / run_id / "red-first"]
        assert fake.count == 0
        ws = Path(engine.state(run_id).values["workspace"])
        assert not (ws / flutter_target.CRITERIA_TEST).exists()
        assert "criteria_tests" not in engine.state(run_id).values
    finally:
        engine.close()


def test_red_first_never_touches_a_follow_ups_workspace(tmp_path: Path) -> None:
    kit = ScriptedFlutterKit()
    engine, run_id, _ = _run(tmp_path, kit)
    try:
        engine.answer(run_id, "result", {"decision": "accept"}, "t")
        ws = Path(engine.state(run_id).values["workspace"])
        before = file_hashes(ws)
        app_id = engine.record.app_of(run_id)
        assert app_id is not None
        kit.calls.clear()
        kit.red_folders.clear()
        follow = engine.start_follow_up(app_id, "a clear button for the log", "feature")
        pending = engine.view(follow).pending or {}
        ids = [c["id"] for c in pending["spec"]["criteria"]]
        # stop the follow-up right after the tests stage: its red first in its own folder
        kit.red_passes = frozenset({ids[-1]})
        view2 = engine.answer(follow, "spec", phone_approve(criteria_ids=tuple(ids)), "t")
        assert view2.summary.stop_reason == f"criterion {ids[-1]} passes on an empty app"
        red = engine.settings.artifacts_dir / follow / "red-first"
        assert kit.red_folders == [red]
        assert ("prepare", ws) not in kit.calls
        # every file of the app's folder is byte for byte the same
        assert file_hashes(ws) == before
    finally:
        engine.close()
