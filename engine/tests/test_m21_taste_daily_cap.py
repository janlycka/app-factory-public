"""M21 R4: review and learn share one local-day cost limit across runs."""

import os
import time
from collections.abc import Iterator
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager, suppress
from dataclasses import dataclass, replace
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from multiprocessing import get_context
from multiprocessing.synchronize import Barrier
from pathlib import Path
from threading import BrokenBarrierError, Event
from typing import Any
from unittest.mock import patch

import pytest
from langchain_core.messages import AIMessage

from app_factory import scenarios
from app_factory.caps import UNKNOWN_CALL_WORST_USD
from app_factory.config import Settings
from app_factory.errors import FollowUpRefusedError, ModelTransientError
from app_factory.plugs import (
    PNG_1X1,
    CheckRequest,
    LiveReviewer,
    Plugs,
    ReviewReply,
    ScriptedChecker,
)
from app_factory.record import Record, RecordSink
from app_factory.runner import Engine
from app_factory.scripted import Reply, ScriptedModels, structured, with_usage
from app_factory.types import CostStatus, ModelCallRecord, ServerKind

REVIEW = "reviewer:r0"
CORRECT = {"decision": "correct", "correction": "Add a heading", "reason": "It helps readers"}
REASON = "daily taste cost cap reached"


@dataclass
class Clock:
    now: datetime = datetime(2026, 12, 11, 22, 30, tzinfo=UTC)

    def __call__(self) -> datetime:
        return self.now


@pytest.fixture
def clock(monkeypatch: pytest.MonkeyPatch) -> Iterator[Clock]:
    with monkeypatch.context() as patch:
        patch.setenv("TZ", "Europe/Berlin")
        time.tzset()
        yield Clock()
    time.tzset()


@pytest.fixture
def engines() -> Iterator[list[Engine]]:
    opened: list[Engine] = []
    yield opened
    for engine in reversed(opened):
        engine.close()


def settings_for(tmp_path: Path, cap: str | None) -> Settings:
    env = {
        "FACTORY_DATA_DIR": os.fspath(tmp_path / "data"),
        "FACTORY_ENV_FILE": os.fspath(tmp_path / "settings"),
        "FACTORY_MODE": "scripted",
        "FACTORY_PRECEDENTS": "off",
    }
    if cap is not None:
        env["FACTORY_TASTE_DAILY_CAP"] = cap
    return Settings.from_env(env)


def engine_for(
    opened: list[Engine],
    settings: Settings,
    clock: Clock,
    reviewer_reply: Reply,
    *,
    plugs: Plugs | None = None,
) -> tuple[Engine, ScriptedModels]:
    replies = scenarios._happy_replies()
    replies[REVIEW] = reviewer_reply
    for role, cost in (("learner", 0.50), ("shape", 0.75)):
        reply = replies[role]
        assert isinstance(reply, AIMessage)
        replies[role] = with_usage(reply, 10, 10, reported_cost_usd=cost)
    models = ScriptedModels(replies, model_ids=dict.fromkeys((REVIEW, "learner", "shape"), "test"))
    engine = Engine(settings, models=models, clock=clock, plugs=plugs)
    opened.append(engine)
    return engine, models


def review_reply(cost: float | None = None) -> AIMessage:
    reply = structured(ReviewReply, {"findings": []})
    return reply if cost is None else with_usage(reply, 10, 10, reported_cost_usd=cost)


def approve_spec(engine: Engine, run_id: str) -> None:
    engine.answer(run_id, "spec", {"decision": "approve"}, "test")


def start_review(engine: Engine) -> str:
    run_id = engine.start("A small checklist")
    approve_spec(engine, run_id)
    return run_id


def assert_stopped(engine: Engine, run_id: str, stage: str) -> None:
    view = engine.view(run_id)
    assert (view.summary.status, view.summary.stop_reason) == ("stopped", REASON)
    assert (view.stages[-1].stage, view.stages[-1].outcome) == (stage, "capped")
    assert engine.state(run_id).values["stop_reason"] == REASON
    assert engine.state(run_id).next == ()
    events = engine.record.events_after(0, run_id)
    assert events[-2].type == "run_stopped" and events[-2].data["reason"] == REASON
    assert events[-1].type == "run_finished" and events[-1].data["outcome"] == "stopped"
    assert not any(row["stage"] == stage for row in engine.record.model_calls(run_id))


@pytest.mark.parametrize(
    ("first_call", "same_day", "next_day"),
    [
        ("2026-12-11T22:30Z", "2026-12-11T22:59Z", "2026-12-11T23:00Z"),
        # A call just after midnight still counts after the clocks go back an hour.
        ("2026-10-24T22:30Z", "2026-10-25T02:00Z", "2026-10-25T23:00Z"),
    ],
)
def test_review_and_learn_share_the_cap_across_runs_and_restart_at_local_midnight(
    tmp_path: Path,
    clock: Clock,
    engines: list[Engine],
    first_call: str,
    same_day: str,
    next_day: str,
) -> None:
    clock.now = datetime.fromisoformat(first_call)
    settings = settings_for(tmp_path, "0.75")
    engine, _ = engine_for(engines, settings, clock, review_reply(0.25))
    first = start_review(engine)
    assert engine.view(first).waiting_for == "result"
    engine.answer(first, "result", CORRECT, "test")
    assert engine.view(first).summary.status == "delivered"
    assert [
        (row["stage"], row["cost_usd"])
        for row in engine.record.model_calls(first)
        if row["stage"] in ("review", "learn")
    ] == [("review", 0.25), ("learn", 0.50)]
    engines.pop().close()

    clock.now = datetime.fromisoformat(same_day)
    engine, models = engine_for(engines, settings, clock, review_reply(0.25))
    stopped = start_review(engine)
    assert_stopped(engine, stopped, "review")
    assert not models.calls_for(REVIEW)

    clock.now = datetime.fromisoformat(next_day)  # Local midnight, still yesterday in UTC.
    tomorrow = start_review(engine)
    assert engine.view(tomorrow).waiting_for == "result"
    assert len(models.calls_for(REVIEW)) == 1


def test_unknown_review_cost_blocks_learn_at_the_worst_case(
    tmp_path: Path, clock: Clock, engines: list[Engine]
) -> None:
    settings = settings_for(tmp_path, str(UNKNOWN_CALL_WORST_USD))
    engine, models = engine_for(engines, settings, clock, review_reply())
    run_id = start_review(engine)
    row = next(row for row in engine.record.model_calls(run_id) if row["stage"] == "review")
    assert (row["cost_status"], row["cost_usd"]) == ("unknown", None)
    engine.answer(run_id, "result", CORRECT, "test")
    assert_stopped(engine, run_id, "learn")
    assert not models.calls_for("learner")


def test_parallel_runs_cannot_both_spend_the_remaining_budget(
    tmp_path: Path, clock: Clock, engines: list[Engine]
) -> None:
    settings = settings_for(tmp_path, "0.25")
    first_started, second_started = Event(), Event()

    def first_reply() -> AIMessage:
        first_started.set()
        second_started.wait(timeout=1)
        return review_reply(0.25)

    def second_reply() -> AIMessage:
        second_started.set()
        return review_reply(0.25)

    first, _ = engine_for(engines, settings, clock, first_reply)
    second, second_models = engine_for(engines, settings, clock, second_reply)
    first_id = first.start("A small checklist")
    second_id = second.start("A small timer")
    with ThreadPoolExecutor(max_workers=2) as pool:
        a = pool.submit(approve_spec, first, first_id)
        assert first_started.wait(timeout=5)
        b = pool.submit(approve_spec, second, second_id)
        a.result(timeout=10)
        b.result(timeout=10)

    assert first.view(first_id).waiting_for == "result"
    assert_stopped(second, second_id, "review")
    assert not second_models.calls_for(REVIEW)


def test_parallel_review_can_use_available_budget_while_the_first_call_is_pending(
    tmp_path: Path, clock: Clock, engines: list[Engine], monkeypatch: pytest.MonkeyPatch
) -> None:
    settings = settings_for(tmp_path, "100")
    second_clock = replace(clock)
    first_started, release_first = Event(), Event()

    def first_reply() -> AIMessage:
        first_started.set()
        assert release_first.wait(timeout=10)
        return review_reply(0.25)

    def advance_past_time_cap(_seconds: float) -> None:
        # If the second run spins on the lock, simulate exhausting its own time budget.
        second_clock.now += timedelta(seconds=settings.caps.max_seconds)

    monkeypatch.setattr("app_factory.record.sleep", advance_past_time_cap)
    first, _ = engine_for(engines, settings, clock, first_reply)
    second, second_models = engine_for(engines, settings, second_clock, review_reply(0.25))
    first_id = first.start("A small checklist")
    second_id = second.start("A small timer")

    with ThreadPoolExecutor(max_workers=1) as pool:
        pending = pool.submit(approve_spec, first, first_id)
        try:
            assert first_started.wait(timeout=5)
            approve_spec(second, second_id)
            view = second.view(second_id)
            assert (view.waiting_for, view.summary.stop_reason) == ("result", None)
            assert len(second_models.calls_for(REVIEW)) == 1
            assert not pending.done()
        finally:
            release_first.set()
        pending.result(timeout=5)
    assert first.view(first_id).waiting_for == "result"


def _crash_in_review_booking(settings: Settings, clock: Clock, run_id: str) -> None:
    opened: list[Engine] = []
    engine, _ = engine_for(opened, settings, clock, review_reply(0.25))
    book = RecordSink.book

    def die_before_booking(sink: RecordSink, call: ModelCallRecord) -> None:
        if sink.stage == "review":
            # The scripted provider has returned a charge. Its final booking has not begun.
            assert call.cost_usd == 0.25
            os._exit(73)
        book(sink, call)

    with patch.object(RecordSink, "book", die_before_booking):
        approve_spec(engine, run_id)


def test_review_charge_still_counts_after_a_crash_before_booking(
    tmp_path: Path, clock: Clock, engines: list[Engine]
) -> None:
    settings = settings_for(tmp_path, str(UNKNOWN_CALL_WORST_USD))
    engine, _ = engine_for(engines, settings, clock, review_reply(0.25))
    run_id = engine.start("A small checklist")
    engines.pop().close()

    worker = get_context("spawn").Process(
        target=_crash_in_review_booking, args=(settings, clock, run_id)
    )
    worker.start()
    try:
        worker.join(timeout=20)
        assert worker.exitcode == 73
    finally:
        if worker.is_alive():
            worker.kill()
            worker.join(timeout=5)

    restarted, models = engine_for(engines, settings, clock, review_reply(0.25))
    stopped = start_review(restarted)
    assert_stopped(restarted, stopped, "review")
    assert not models.calls_for(REVIEW)

    clock.now = datetime(2026, 12, 11, 23, tzinfo=UTC)
    assert restarted.view(start_review(restarted)).waiting_for == "result"
    assert len(models.calls_for(REVIEW)) == 1


def test_resuming_after_midnight_applies_the_saved_correction_without_repeating_paid_steps(
    tmp_path: Path, clock: Clock, engines: list[Engine]
) -> None:
    settings = settings_for(tmp_path, "0.25")
    engine, models = engine_for(engines, settings, clock, review_reply(0.25))
    run_id = start_review(engine)
    engine.answer(run_id, "result", CORRECT, "test")
    assert_stopped(engine, run_id, "learn")
    assert not models.calls_for("learner")
    prior_calls = engine.record.model_calls(run_id)
    assert [row["role"] for row in prior_calls if row["cost_usd"]] == ["shape", REVIEW]
    engine.resume(run_id)
    assert_stopped(engine, run_id, "learn")
    assert len([row for row in engine.record.stages(run_id) if row.stage == "learn"]) == 1
    engines.pop().close()

    clock.now = datetime(2026, 12, 11, 23, tzinfo=UTC)
    restarted, models = engine_for(engines, settings, clock, review_reply(0.25))
    view = restarted.resume(run_id)
    assert (view.summary.status, view.summary.stop_reason) == ("delivered", None)
    assert [call.role for call in models.calls] == ["learner"]
    calls = restarted.record.model_calls(run_id)
    assert calls[:-1] == prior_calls
    assert (calls[-1]["stage"], calls[-1]["cost_usd"]) == ("learn", 0.50)
    assert restarted.state(run_id).values["result_decision"]["correction"] == CORRECT["correction"]
    rule = restarted.rulebook.for_run(run_id)
    assert rule is not None and rule.reason == CORRECT["reason"]
    events = restarted.record.events_after(0, run_id)
    assert [e.type for e in events].count("run_resumed") == 1
    assert [e.data["outcome"] for e in events if e.type == "run_finished"] == [
        "stopped",
        "delivered",
    ]


def test_follow_up_waiting_for_review_keeps_its_workspace_until_resume(
    tmp_path: Path, clock: Clock, engines: list[Engine]
) -> None:
    settings = settings_for(tmp_path, "0.25")
    engine, _ = engine_for(engines, settings, clock, review_reply(0.25))
    first = start_review(engine)
    engine.answer(first, "result", {"decision": "accept"}, "test")
    app_id = engine.record.app_of(first)
    assert app_id is not None
    follow_up = engine.start_follow_up(app_id, "Add a heading", "feature")
    approve_spec(engine, follow_up)
    assert_stopped(engine, follow_up, "review")
    with pytest.raises(FollowUpRefusedError, match="app is busy"):
        engine.start_follow_up(app_id, "Add a footer", "feature")
    engines.pop().close()

    clock.now = datetime(2026, 12, 11, 23, tzinfo=UTC)
    restarted, models = engine_for(engines, settings, clock, review_reply(0.25))
    assert restarted.resume(follow_up).waiting_for == "result"
    assert [call.role for call in models.calls] == [REVIEW]
    assert (
        restarted.answer(follow_up, "result", {"decision": "accept"}, "test").summary.status
        == "delivered"
    )


class CheckerWithScreenshot(ScriptedChecker):
    def check(self, req: CheckRequest) -> dict[str, Any]:
        result = super().check(req)
        if req.only is None:
            req.artifacts.mkdir(parents=True, exist_ok=True)
            screenshot = req.artifacts / "review.png"
            screenshot.write_bytes(PNG_1X1)
            result["review_image"] = screenshot.relative_to(req.data_dir).as_posix()
        return result


def test_next_day_resume_skips_the_refused_screenshot(
    tmp_path: Path, clock: Clock, engines: list[Engine]
) -> None:
    settings = settings_for(tmp_path, "0.50")
    plugs = replace(
        scenarios._scripted_plugs(), checker=CheckerWithScreenshot(), reviewer=LiveReviewer()
    )

    def reject_images() -> AIMessage:
        message = models.calls_for(REVIEW)[-1].messages[-1]
        if isinstance(message.content, list):
            raise ModelTransientError("reviewer", "BadRequestError", status=400)
        return review_reply(0.25)

    engine, models = engine_for(engines, settings, clock, reject_images, plugs=plugs)
    run_id = start_review(engine)
    view = engine.view(run_id)
    assert (view.summary.status, view.summary.stop_reason) == ("stopped", REASON)
    (refused,) = models.calls_for(REVIEW)
    assert isinstance(refused.messages[-1].content, list)
    prior = [row for row in engine.record.model_calls(run_id) if row["stage"] == "review"]
    assert [(row["outcome"], row["cost_status"]) for row in prior] == [("error", "unknown")]
    engines.pop().close()

    clock.now = datetime(2026, 12, 11, 23, tzinfo=UTC)
    restarted, models = engine_for(engines, settings, clock, reject_images, plugs=plugs)
    view = restarted.resume(run_id)
    (fallback,) = models.calls_for(REVIEW)
    assert isinstance(fallback.messages[-1].content, str)
    assert view.waiting_for == "result"
    assert restarted.state(run_id).values["reviews"][-1]["image"] is False
    reviews = [row for row in restarted.record.model_calls(run_id) if row["stage"] == "review"]
    assert reviews[:-1] == prior
    assert (reviews[-1]["outcome"], reviews[-1]["cost_usd"]) == ("ok", 0.25)


def _approve_in_process(
    settings: Settings, clock: Clock, run_id: str, ready: Barrier, spend_read: Barrier
) -> None:
    opened: list[Engine] = []
    model_call = RecordSink.model_call
    taste_spend = Record._taste_spend

    @contextmanager
    def synchronized_call(
        sink: RecordSink,
        *,
        role: str,
        model_id: str,
        server: ServerKind,
        initial_cost: tuple[float | None, CostStatus],
    ) -> Iterator[tuple[datetime, RecordSink]]:
        if sink.stage == "review":
            ready.wait(timeout=10)
        with model_call(
            sink, role=role, model_id=model_id, server=server, initial_cost=initial_cost
        ) as reservation:
            yield reservation

    def overlap_empty_reads(record: Record, at: datetime) -> Decimal:
        spend = taste_spend(record, at)
        if spend == 0:
            # A process-local lock lets both read zero before either inserts. With the
            # shared lock the other process can read only after this reservation commits.
            with suppress(BrokenBarrierError):
                spend_read.wait(timeout=2)
        return spend

    engine, models = engine_for(opened, settings, clock, review_reply(0.25))
    try:
        with (
            patch.object(RecordSink, "model_call", synchronized_call),
            patch.object(Record, "_taste_spend", overlap_empty_reads),
        ):
            approve_spec(engine, run_id)
        assert len(models.calls_for(REVIEW)) == int(engine.view(run_id).waiting_for == "result")
    finally:
        engine.close()


def test_processes_sharing_a_record_can_only_spend_the_remaining_budget_once(
    tmp_path: Path, clock: Clock, engines: list[Engine]
) -> None:
    settings = settings_for(tmp_path, "0.25")
    engine, _ = engine_for(engines, settings, clock, review_reply(0.25))
    run_ids = [engine.start(idea) for idea in ("A small checklist", "A small timer")]
    ctx = get_context("spawn")
    ready = ctx.Barrier(2)
    spend_read = ctx.Barrier(2)
    workers = [
        ctx.Process(target=_approve_in_process, args=(settings, clock, run_id, ready, spend_read))
        for run_id in run_ids
    ]
    for worker in workers:
        worker.start()
    try:
        for worker in workers:
            worker.join(timeout=20)
            assert worker.exitcode == 0
    finally:
        for worker in workers:
            if worker.is_alive():
                worker.kill()
                worker.join(timeout=5)

    waiting = [run_id for run_id in run_ids if engine.view(run_id).waiting_for == "result"]
    assert len(waiting) == 1
    blocked = next(run_id for run_id in run_ids if run_id != waiting[0])
    assert_stopped(engine, blocked, "review")
    reviews = [row for row in engine.record.model_calls(waiting[0]) if row["stage"] == "review"]
    assert [row["cost_usd"] for row in reviews] == [0.25]


def test_spend_in_the_last_hour_of_the_25_hour_day_counts_toward_that_day(
    tmp_path: Path, clock: Clock, engines: list[Engine]
) -> None:
    settings = settings_for(tmp_path, "0.25")
    engine, models = engine_for(engines, settings, clock, review_reply(0.25))
    clock.now = datetime(2026, 10, 25, 22, 30, tzinfo=UTC)  # 23:30 in Berlin.
    booked = start_review(engine)
    assert engine.view(booked).waiting_for == "result"
    clock.now = datetime(2026, 10, 25, 22, 59, tzinfo=UTC)
    assert_stopped(engine, start_review(engine), "review")
    assert len(models.calls_for(REVIEW)) == 1
    clock.now = datetime(2026, 10, 25, 23, tzinfo=UTC)
    assert engine.view(start_review(engine)).waiting_for == "result"
    assert len(models.calls_for(REVIEW)) == 2


@pytest.mark.parametrize("cap", [None, "0"])
def test_unset_and_zero_allow_taste_spend_well_above_a_default_cap(
    tmp_path: Path, clock: Clock, engines: list[Engine], cap: str | None
) -> None:
    settings = settings_for(tmp_path, cap)
    settings = replace(settings, caps=replace(settings.caps, max_cost_usd=25))
    engine, models = engine_for(engines, settings, clock, review_reply(10.0))
    spend = 0.0
    for _ in range(12):
        run_id = start_review(engine)
        assert engine.view(run_id).waiting_for == "result"
        spend += sum(
            row["cost_usd"] for row in engine.record.model_calls(run_id) if row["stage"] == "review"
        )
    assert spend == 120.0
    assert len(models.calls_for(REVIEW)) == 12


@pytest.mark.parametrize("cap", [None, "0"])
def test_unset_and_zero_disable_the_cap(
    tmp_path: Path, clock: Clock, engines: list[Engine], cap: str | None
) -> None:
    engine, models = engine_for(engines, settings_for(tmp_path, cap), clock, review_reply(0.50))
    for _ in range(2):
        assert engine.view(start_review(engine)).waiting_for == "result"
    assert len(models.calls_for(REVIEW)) == 2


@pytest.mark.parametrize("cap", ["-1", "nan", "inf", "invalid"])
def test_invalid_caps_name_the_setting(tmp_path: Path, cap: str) -> None:
    with pytest.raises(ValueError, match="FACTORY_TASTE_DAILY_CAP"):
        settings_for(tmp_path, cap)
