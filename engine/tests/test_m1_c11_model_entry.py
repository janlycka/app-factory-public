"""C11: every model call of a scripted run goes through the one entry point (under the
deadline) and is booked once in `model_calls` and as a `model_call` event; scripted ids
cost 0, an unreported cost is booked unknown, never 0."""

from dataclasses import replace

import pytest

from app_factory.config import Settings
from app_factory.runner import Engine, auto_approve
from app_factory.scripted import ScriptedModels


def _run(settings: Settings, scenario: str) -> tuple[Engine, str]:
    engine = Engine(replace(settings, scenario=scenario))
    run_id = engine.start("a todo app")
    auto_approve(engine, run_id)
    return engine, run_id


def test_every_call_is_under_the_deadline_and_booked_once(tmp_settings: Settings) -> None:
    engine, run_id = _run(tmp_settings, "happy")
    try:
        scripted = engine.models
        assert isinstance(scripted, ScriptedModels)
        roles = [c.role for c in scripted.calls]
        assert roles == [
            "shape",
            "overview",  # M22: one light call for the spec's overview (ADR-025)
            "layouts",  # M8: one light call for the layouts
            "builder:r0",
            "reviewer:r0",
            "builder:r1",
            "reviewer:r1",
        ]
        assert all(c.under_deadline for c in scripted.calls)
        events = [e for e in engine.record.events_after(0, run_id) if e.type == "model_call"]
        assert [e.data["role"] for e in events] == roles
        assert {(e.data["cost_usd"], e.data["cost_status"]) for e in events} == {(0.0, "scripted")}
        rows = engine.record.stages(run_id)
        assert sum(1 for c in scripted.calls) == len(events)
        assert sum(r.cost_usd for r in rows) == 0.0
        usage = engine.record.usage(run_id)
        assert (usage.cost_known_usd, usage.unknown_calls) == (0.0, 0)
    finally:
        engine.close()


def test_unreported_cost_is_unknown_never_zero(tmp_settings: Settings) -> None:
    engine, run_id = _run(tmp_settings, "unknown-cost")
    try:
        events = [e for e in engine.record.events_after(0, run_id) if e.type == "model_call"]
        assert events
        assert {(e.data["cost_usd"], e.data["cost_status"]) for e in events} == {(None, "unknown")}
        usage = engine.record.usage(run_id)
        assert usage.unknown_calls == len(events)
        assert usage.cost_known_usd == 0.0
        # four unknown calls count 4 x 0.50 USD against the 2.00 USD cap
        assert engine.record.run(run_id).stop_reason == "cap:cost"  # type: ignore[union-attr]
    finally:
        engine.close()


def test_priced_calls_book_their_estimate(tmp_settings: Settings) -> None:
    engine, run_id = _run(tmp_settings, "priced")
    try:
        events = [e for e in engine.record.events_after(0, run_id) if e.type == "model_call"]
        assert len(events) == 7  # M8, M22: shape, overview, layouts, 2 builds, 2 reviews
        for e in events:
            assert e.data["cost_status"] == "estimate"
            # haiku: 1000 in x 0.10 + 500 out x 0.50 per million tokens
            assert e.data["cost_usd"] == pytest.approx(0.00035)
        usage = engine.record.usage(run_id)
        assert usage.cost_known_usd == pytest.approx(7 * 0.00035)
        assert usage.unknown_calls == 0
        assert engine.record.run(run_id).status == "delivered"  # type: ignore[union-attr]
    finally:
        engine.close()
