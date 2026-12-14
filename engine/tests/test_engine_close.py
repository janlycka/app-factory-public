"""`Engine.close()` never closes the record under a live background run: when a thread is
still alive after the wait, it leaves the connections open."""

import dataclasses
import logging

import pytest

from app_factory.config import Settings
from app_factory.runner import Engine


def test_close_leaves_the_record_open_while_a_run_is_alive(
    tmp_settings: Settings, caplog: pytest.LogCaptureFixture
) -> None:
    settings = dataclasses.replace(tmp_settings, scenario="slow-build")
    engine = Engine(settings)
    run_id = engine.start("a todo app")
    engine.answer_background(run_id, "spec", {"decision": "approve"}, "test")
    with caplog.at_level(logging.WARNING, logger="app_factory.runner"):
        engine.close(timeout=0.2)
    assert any("still running" in r.getMessage() for r in caplog.records)
    assert engine.record.run(run_id) is not None  # still open
    for r in range(3):
        (settings.data_dir / f"gate-build-r{r}").touch()
    engine.close()
    assert all(not t.is_alive() for t in engine.threads)
