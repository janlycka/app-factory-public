"""A call that succeeded but failed to book (`MeterError`) is not retried, so it is not
paid again: the attempt is recorded `failed` with `MeterError` and the run stops with
reason `refused:meter`."""

from dataclasses import dataclass
from typing import Any

from langchain_core.messages import HumanMessage

from app_factory import models, scenarios
from app_factory.config import Settings
from app_factory.errors import EngineError, MeterError
from app_factory.plugs import BuildRequest
from app_factory.runner import Engine
from app_factory.types import CallSink, ModelCallRecord


@dataclass
class BrokenMeter:
    inner: CallSink

    def budget(self) -> str | None:
        return self.inner.budget()

    def book(self, call: ModelCallRecord) -> None:
        raise OSError("disk full")


@dataclass
class UnbookableBuilder:
    """Makes one model call whose booking fails."""

    calls: int = 0

    def build(self, req: BuildRequest) -> dict[str, Any]:
        self.calls += 1
        models.invoke_model(
            req.models("builder:r0", "builder"),
            [HumanMessage("build")],
            seconds=10,
            what="builder",
            role="builder:r0",
            sink=BrokenMeter(req.sink),
        )
        return {"status": "done", "summary": "", "assumptions": [], "files": []}


def test_meter_error_is_not_an_engine_error() -> None:
    assert not issubclass(MeterError, EngineError)


def test_meter_failure_stops_the_run_without_a_retry(tmp_settings: Settings) -> None:
    sc = scenarios.load("happy", tmp_settings.data_dir)
    builder = UnbookableBuilder()
    sc.plugs.builder = builder
    engine = Engine(tmp_settings, plugs=sc.plugs, models=sc.models)
    try:
        run_id = engine.start("a todo app")
        engine.answer(run_id, "spec", {"decision": "approve"}, "test")
        assert builder.calls == 1
        build = [r for r in engine.record.stages(run_id) if r.stage == "build"]
        assert [(r.attempt, r.outcome, r.error) for r in build] == [(1, "failed", "MeterError")]
        summary = engine.record.run(run_id)
        assert summary is not None
        assert (summary.status, summary.stop_reason) == ("stopped", "refused:meter")
        events = engine.record.events_after(0, run_id)
        assert [e.type for e in events[-2:]] == ["run_stopped", "run_finished"]
        assert events[-2].data == {"reason": "refused:meter"}
    finally:
        engine.close()
