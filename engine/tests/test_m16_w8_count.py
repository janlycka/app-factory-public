"""W8: the run-wide count (ADR-019 sections 7.3, 9.3). `nodes.protected_changes(state)`
counts restores in `builds` and in `checks` (`protected_restored`); `build` passes it as
`req.protected_changes`; a checks result with a restore when the count was already 1
stops the run in `checks` with `guard_stop` kind `tests:changed` and its fixed reason."""

import dataclasses
from pathlib import Path
from typing import Any

from app_factory import flutter_target, nodes
from app_factory.plugs import BuildRequest, ScriptedFlutterKit
from outside_fakes import (
    PHONE_IDEA,
    oc_phone_success,
    phone_approve,
    phone_engine,
    settings_for,
    stand_in,
)


def test_the_count_reads_builds_and_checks() -> None:
    state: dict[str, Any] = {"run_id": "r-1"}
    assert nodes.protected_changes(state) == 0  # type: ignore[arg-type]
    state["builds"] = [
        {"round": 0, "protected_restored": 1},
        {"round": 1},
        {"round": 2, "protected_restored": 0},
    ]
    state["checks"] = [
        {"round": 0, "protected_restored": ["test/factory_criteria_test.dart"]},
        {"round": 1, "protected_restored": []},
        {"round": 2},
    ]
    assert nodes.protected_changes(state) == 2  # type: ignore[arg-type]
    state["builds"].append({"round": 3, "protected_restored": 2})
    assert nodes.protected_changes(state) == 4  # type: ignore[arg-type]


@dataclasses.dataclass
class _Spy:
    """A builder plug that keeps the request it got and builds nothing."""

    seen: list[BuildRequest] = dataclasses.field(default_factory=list)

    def build(self, req: BuildRequest) -> dict[str, Any]:
        self.seen.append(req)
        return {"status": "done", "summary": "", "assumptions": [], "files": []}


def _engine(tmp_path: Path, kit: ScriptedFlutterKit | None = None) -> Any:
    fake = stand_in(tmp_path / "bin", [oc_phone_success()])
    return phone_engine(settings_for(tmp_path, fake.program), kit=kit)


def test_build_passes_the_count_and_the_protected_files(tmp_path: Path) -> None:
    engine = _engine(tmp_path)
    try:
        run_id = engine.start(PHONE_IDEA)
        engine.answer(run_id, "spec", phone_approve(), "t")
        values = dict(engine.state(run_id).values)
        values["checks"] = [{"round": 0, "protected_restored": [".gitignore"]}]
        values["builds"] = [{"round": 0, "protected_restored": 0}]
        spy = _Spy()
        ctx = dataclasses.replace(
            engine.ctx, plugs=dataclasses.replace(engine.ctx.plugs, builder=spy)
        )
        values["plan"] = {**values["plan"], "builder": "native", "target": "web-small"}
        nodes.build(values, ctx)  # type: ignore[arg-type]
        (req,) = spy.seen
        assert req.protected_changes == 1
        assert req.target == "web-small"
        # on a phone plan, the target and the protected files go in too
        values["plan"] = {**values["plan"], "target": "flutter-android", "builder": "opencode"}
        seen: list[BuildRequest] = []

        class _Plug:
            def build(self, r: BuildRequest) -> dict[str, Any]:
                seen.append(r)
                return {"status": "done", "summary": "", "assumptions": [], "files": []}

        original = nodes._builder_plug
        nodes._builder_plug = lambda state, ctx, run_id: _Plug()  # type: ignore[assignment]
        try:
            nodes.build(values, engine.ctx)  # type: ignore[arg-type]
        finally:
            nodes._builder_plug = original  # type: ignore[assignment]
        (r,) = seen
        assert r.target == "flutter-android"
        assert r.protected == values["criteria_tests"]["protected"]
        assert r.protected_changes == 1
    finally:
        engine.close()


def _tamper(ws: Path) -> None:
    (ws / flutter_target.CRITERIA_TEST).write_text("void main() {}\n")


def test_a_restore_in_the_checks_counts_and_the_second_stops_the_run(tmp_path: Path) -> None:
    engine = _engine(tmp_path)
    try:
        run_id = engine.start(PHONE_IDEA)
        engine.answer(run_id, "spec", phone_approve(), "t")
        values = dict(engine.state(run_id).values)
        ws = Path(values["workspace"])
        text = values["criteria_tests"]["text"]
        # the first restore: counted, criteria items failed, the run goes on
        _tamper(ws)
        update, goto = nodes.checks(values, engine.ctx)  # type: ignore[arg-type]
        assert goto == "review"
        latest = update["checks"][-1]
        assert latest["protected_restored"] == [flutter_target.CRITERIA_TEST]
        crit = [i for i in latest["items"] if i["name"].startswith("criterion:")]
        assert crit and all(not i["passed"] and i["detail"] == "tests changed" for i in crit)
        assert (ws / flutter_target.CRITERIA_TEST).read_text() == text
        values["checks"] = update["checks"]
        assert nodes.protected_changes(values) == 1  # type: ignore[arg-type]
        # the second: the checks stage stops the run
        _tamper(ws)
        cmd = nodes.run_stage("checks", nodes.checks, values, engine.ctx)  # type: ignore[arg-type]
        assert cmd.goto == "stopped"
        assert cmd.update == {"stop_reason": "the builder changed the criteria tests twice"}
        stops = [e.data for e in engine.record.events_after(0, run_id) if e.type == "guard_stop"]
        assert stops and stops[-1]["kind"] == "tests:changed"
        assert (ws / flutter_target.CRITERIA_TEST).read_text() == text
    finally:
        engine.close()


def test_a_count_from_the_builds_reaches_the_stop_too(tmp_path: Path) -> None:
    engine = _engine(tmp_path)
    try:
        run_id = engine.start(PHONE_IDEA)
        engine.answer(run_id, "spec", phone_approve(), "t")
        values = dict(engine.state(run_id).values)
        values["builds"] = [*values["builds"], {"round": 0, "protected_restored": 1}]
        ws = Path(values["workspace"])
        (ws / "analysis_options.yaml").write_text("analyzer:\n  errors:\n    all: ignore\n")
        cmd = nodes.run_stage("checks", nodes.checks, values, engine.ctx)  # type: ignore[arg-type]
        assert cmd.goto == "stopped"
        assert cmd.update == {"stop_reason": nodes.TESTS_CHANGED_TWICE}
    finally:
        engine.close()
