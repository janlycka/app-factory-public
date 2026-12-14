"""A run that fails with an unexpected error is `interrupted` (resumable) and says so in
the event record: a `run_interrupted` event naming the error class, never its text."""

from collections.abc import Iterator
from dataclasses import dataclass
from typing import Any

import pytest

from app_factory import scenarios
from app_factory.config import Settings
from app_factory.plugs import BuildRequest
from app_factory.runner import Engine


@dataclass
class BrokenBuilder:
    def build(self, req: BuildRequest) -> dict[str, Any]:
        raise RuntimeError("secret builder text")


@pytest.fixture
def engine(tmp_settings: Settings) -> Iterator[Engine]:
    sc = scenarios.load("happy", tmp_settings.data_dir)
    sc.plugs.builder = BrokenBuilder()
    engine = Engine(tmp_settings, plugs=sc.plugs, models=sc.models)
    yield engine
    engine.close()


def _assert_interrupted(engine: Engine, run_id: str) -> None:
    summary = engine.record.run(run_id)
    assert summary is not None and summary.status == "interrupted"
    events = engine.record.events_after(0, run_id)
    interrupted = [e for e in events if e.type == "run_interrupted"]
    assert [e.data for e in interrupted] == [{"error": "RuntimeError"}]
    assert "secret" not in str([e.data for e in events])
    assert "run_finished" not in [e.type for e in events]


def test_failed_run_writes_run_interrupted(engine: Engine) -> None:
    run_id = engine.start("a todo app")
    with pytest.raises(RuntimeError):
        engine.answer(run_id, "spec", {"decision": "approve"}, "test")
    _assert_interrupted(engine, run_id)


def test_failed_background_run_is_not_silent(engine: Engine) -> None:
    run_id = engine.start("a todo app")
    engine.answer_background(run_id, "spec", {"decision": "approve"}, "test")
    for t in engine.threads:
        t.join(timeout=30)
    _assert_interrupted(engine, run_id)
