"""Taking a run waits briefly for a holder that is about to let go (the window between a
run reaching its question and releasing its claim), instead of answering busy at once."""

import threading
import time

import pytest

from app_factory import runner
from app_factory.config import Settings
from app_factory.errors import RunBusyError
from app_factory.runner import Engine


def test_answer_waits_for_a_run_that_is_settling(tmp_settings: Settings) -> None:
    engine = Engine(tmp_settings)
    try:
        run_id = engine.start("a small timer")
        lock = engine._lock(run_id)  # pyright: ignore[reportPrivateUsage]
        lock.acquire()
        threading.Timer(0.3, lock.release).start()
        started = time.monotonic()
        engine.answer(run_id, "spec", {"decision": "approve", "answers": {}}, "test")
        assert time.monotonic() - started >= 0.25
        assert engine.view(run_id).waiting_for == "result"
    finally:
        engine.close()


def test_a_run_held_longer_is_busy(tmp_settings: Settings, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(runner, "SETTLE_SECONDS", 0.1)
    engine = Engine(tmp_settings)
    try:
        run_id = engine.start("a small timer")
        lock = engine._lock(run_id)  # pyright: ignore[reportPrivateUsage]
        lock.acquire()
        try:
            with pytest.raises(RunBusyError):
                engine.answer(run_id, "spec", {"decision": "approve", "answers": {}}, "test")
        finally:
            lock.release()
    finally:
        engine.close()
