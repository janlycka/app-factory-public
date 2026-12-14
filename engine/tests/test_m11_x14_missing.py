"""X14: the outside builder's program is missing at build time (ADR-017 section 2.5). The
stand-in is deleted after the approval; the run stops with `builder: opencode not found`,
the build stage is not retried, nothing is booked; a restart (M60) stops the same way."""

from pathlib import Path
from typing import Any

import pytest

from app_factory import nodes
from outside_fakes import approve, engine_for, oc_success, settings_for, stand_in


def test_a_missing_program_stops_the_run(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    fake = stand_in(tmp_path / "bin", [oc_success()])
    real_plan = nodes.STAGES["plan"]

    def plan_then_delete(state: Any, ctx: Any, at: Any = None) -> tuple[dict[str, Any], str]:
        fake.program.unlink(missing_ok=True)  # removed between the approval and the build
        return real_plan(state, ctx, at)

    monkeypatch.setitem(nodes.STAGES, "plan", plan_then_delete)
    engine = engine_for(settings_for(tmp_path, fake.program))
    try:
        run_id = engine.start("a shopping list")
        view = engine.answer(run_id, "spec", approve(), "t")
        assert view.summary.status == "stopped"
        assert view.summary.stop_reason == "builder: opencode not found"
        builds = [s.outcome for s in engine.record.stages(run_id) if s.stage == "build"]
        assert builds == ["failed"]
        assert [c for c in engine.record.model_calls(run_id) if c["stage"] == "build"] == []
        assert fake.count == 0
        # M60: a stopped run restarts at the stage that stopped it; with the program still
        # missing it stops again the same way, and still no call is made
        view = engine.resume(run_id)
        assert view.summary.stop_reason == "builder: opencode not found"
        assert fake.count == 0
    finally:
        engine.close()


def test_a_flutter_plan_never_reaches_the_built_in_builder(tmp_path: Path) -> None:
    """`build` checks the target again (ADR-017 section 2.4). M16 (ADR-019, W6) turned
    this round: an outside builder now builds phone apps, and `web-small only` holds for
    `native`, which an old checkpoint could still carry."""
    fake = stand_in(tmp_path / "bin", [oc_success()])
    engine = engine_for(settings_for(tmp_path, fake.program))
    try:
        run_id = engine.start("a shopping list")
        engine.answer(run_id, "spec", approve(), "t")
        values = dict(engine.state(run_id).values)
        values["plan"] = {**values["plan"], "target": "flutter-android", "builder": "native"}
        from app_factory.errors import OutsideStopError

        with pytest.raises(OutsideStopError, match="web-small only"):
            nodes.build(values, engine.ctx)  # type: ignore[arg-type]
    finally:
        engine.close()
