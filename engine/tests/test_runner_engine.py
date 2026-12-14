"""The engine's answer, resume, background and view paths (ADR-002 sections 4, 9)."""

import threading
from collections.abc import Iterator

import pytest

from app_factory.config import Settings
from app_factory.errors import (
    InvalidAnswerError,
    RunBusyError,
    RunNotFoundError,
    RunNotWaitingError,
)
from app_factory.runner import Engine, auto_approve, validate_answer


@pytest.fixture
def engine(tmp_settings: Settings) -> Iterator[Engine]:
    engine = Engine(tmp_settings)
    yield engine
    engine.close()


def test_unknown_run_is_not_found(engine: Engine) -> None:
    with pytest.raises(RunNotFoundError):
        engine.answer("r-20261204-ffffff", "spec", {"decision": "approve"}, "t")
    with pytest.raises(RunNotFoundError):
        engine.view("r-20261204-ffffff")
    with pytest.raises(RunNotFoundError):
        engine.resume("r-20261204-ffffff")


def test_view_shows_the_pending_spec(engine: Engine) -> None:
    run_id = engine.start("a todo app")
    view = engine.view(run_id)
    assert view.summary.status == "waiting"
    assert view.waiting_for == "spec"
    assert view.pending is not None and view.pending["questions"] == ["Who uses it?"]
    assert [s.stage for s in view.stages] == ["intake", "shape", "layouts"]


def test_wrong_kind_and_invalid_answers_leave_the_run_waiting(engine: Engine) -> None:
    run_id = engine.start("a todo app")
    with pytest.raises(RunNotWaitingError):
        engine.answer(run_id, "result", {"decision": "accept"}, "t")
    with pytest.raises(InvalidAnswerError) as info:
        engine.answer(run_id, "spec", {"decision": "maybe", "secret": "x"}, "t")
    assert info.value.fields == ["decision", "secret"]
    assert "x" not in str(info.value).replace("invalid answer", "")
    assert engine.view(run_id).waiting_for == "spec"
    # the run was released: it can be answered now
    view = engine.answer(run_id, "spec", {"decision": "approve", "edited_text": "Edited."}, "t")
    assert view.waiting_for == "result"
    assert engine.state(run_id).values["spec"]["text"] == "Edited."


def test_validate_answer_names_missing_fields() -> None:
    with pytest.raises(InvalidAnswerError) as info:
        validate_answer("result", {"decision": "correct", "correction": " "})
    assert info.value.fields == ["correction", "reason"]
    assert validate_answer("result", {"decision": "accept"})["decision"] == "accept"


def test_resume_while_waiting_only_reports(engine: Engine) -> None:
    run_id = engine.start("a todo app")
    view = engine.resume(run_id)
    assert view.waiting_for == "spec"
    types = [e.type for e in engine.record.events_after(0, run_id)]
    assert types.count("run_resumed") == 1
    assert types.count("waiting_for_approval") == 1  # deduped by interrupt id
    assert types.count("stage_started") == 3  # intake, shape, layouts


def test_resume_of_a_finished_run_is_refused(engine: Engine) -> None:
    run_id = engine.start("a todo app")
    auto_approve(engine, run_id)
    with pytest.raises(RunNotWaitingError):
        engine.resume(run_id)
    with pytest.raises(RunNotWaitingError):
        engine.answer(run_id, "result", {"decision": "accept"}, "t")


def test_a_run_owned_by_another_thread_is_busy(engine: Engine) -> None:
    run_id = engine.start("a todo app")
    claimed = threading.Event()

    def other() -> None:
        assert engine.record.claim(run_id)
        claimed.set()

    t = threading.Thread(target=other)
    t.start()
    t.join()
    assert claimed.is_set()
    with pytest.raises(RunBusyError):
        engine.answer(run_id, "spec", {"decision": "approve"}, "t")
    engine.record.release(run_id)
    assert engine.answer(run_id, "spec", {"decision": "approve"}, "t").waiting_for == "result"


def _join(engine: Engine) -> None:
    for t in engine.threads:
        t.join(timeout=30)


def test_background_calls_run_in_threads(engine: Engine) -> None:
    run_id = engine.start_background("a todo app")
    _join(engine)
    assert engine.view(run_id).waiting_for == "spec"
    with pytest.raises(InvalidAnswerError):
        engine.answer_background(run_id, "spec", {"decision": "nope"}, "api")
    engine.answer_background(run_id, "spec", {"decision": "approve"}, "api")
    _join(engine)
    assert engine.view(run_id).waiting_for == "result"
    engine.resume_background(run_id)  # waiting: only reports
    engine.answer_background(run_id, "result", {"decision": "accept"}, "api")
    _join(engine)
    view = engine.view(run_id)
    assert view.summary.status == "delivered"
    givens = [e.data for e in engine.record.events_after(0, run_id) if e.type == "approval_given"]
    assert [g["by"] for g in givens] == ["api", "api"]
    assert [s.run_id for s in engine.runs()] == [run_id]
