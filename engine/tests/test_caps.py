"""Caps: each cap at its boundary, the order of reasons, the record's JSON form."""

import pytest

from app_factory import caps
from app_factory.caps import UNKNOWN_CALL_WORST_USD, Caps
from app_factory.types import RunUsage

C = Caps(max_steps=10, max_seconds=60.0, max_cost_usd=1.0, max_retries=2)


def test_defaults() -> None:
    assert Caps() == Caps(
        max_steps=40,
        max_seconds=1800.0,
        max_cost_usd=2.0,
        max_retries=2,
        max_builder_calls=20,
        stall_steps=6,
        repeat_limit=3,
    )
    assert UNKNOWN_CALL_WORST_USD == 0.50


def test_nothing_used() -> None:
    assert caps.check_caps(C, RunUsage(), "build", 0) is None
    assert caps.check_budget(C, RunUsage()) is None


def test_steps_boundary() -> None:
    assert caps.check_caps(C, RunUsage(steps=9), "build", 0) is None
    assert caps.check_caps(C, RunUsage(steps=10), "build", 0) == "cap:steps"


def test_time_boundary() -> None:
    assert caps.check_caps(C, RunUsage(seconds=59.999), "build", 0) is None
    assert caps.check_caps(C, RunUsage(seconds=60.0), "build", 0) == "cap:time"
    assert caps.check_budget(C, RunUsage(seconds=60.0)) == "cap:time"


def test_cost_boundary_known() -> None:
    assert caps.check_caps(C, RunUsage(cost_known_usd=0.99), "build", 0) is None
    assert caps.check_caps(C, RunUsage(cost_known_usd=1.0), "build", 0) == "cap:cost"
    assert caps.check_budget(C, RunUsage(cost_known_usd=1.0)) == "cap:cost"


def test_unknown_calls_count_at_worst_case() -> None:
    assert caps.check_budget(C, RunUsage(unknown_calls=1)) is None
    assert caps.check_budget(C, RunUsage(unknown_calls=2)) == "cap:cost"
    assert caps.check_budget(C, RunUsage(unknown_calls=1, cost_known_usd=0.5)) == "cap:cost"


def test_retries_boundary_per_stage_and_round() -> None:
    two = RunUsage(failed_attempts={"build:0": 2})
    three = RunUsage(failed_attempts={"build:0": 3})
    assert caps.check_caps(C, two, "build", 0) is None
    assert caps.check_caps(C, three, "build", 0) == "cap:retries"
    assert caps.check_caps(C, three, "build", 1) is None
    assert caps.check_caps(C, three, "review", 0) is None


def test_budget_ignores_steps_and_retries() -> None:
    usage = RunUsage(steps=100, failed_attempts={"build:0": 9})
    assert caps.check_budget(C, usage) is None


def test_order_retries_steps_time_cost() -> None:
    everything = RunUsage(
        steps=10, seconds=60.0, cost_known_usd=1.0, failed_attempts={"build:0": 3}
    )
    assert caps.check_caps(C, everything, "build", 0) == "cap:retries"
    assert caps.check_caps(C, everything, "plan", 0) == "cap:steps"
    no_steps = everything.model_copy(update={"steps": 0})
    assert caps.check_caps(C, no_steps, "plan", 0) == "cap:time"
    no_time = no_steps.model_copy(update={"seconds": 0.0})
    assert caps.check_caps(C, no_time, "plan", 0) == "cap:cost"


def test_dict_round_trip() -> None:
    c = Caps(max_steps=3, max_seconds=2.5, max_cost_usd=0.1, max_retries=0, max_builder_calls=1)
    assert Caps.from_dict(c.to_dict()) == c
    assert Caps.from_dict({}) == Caps()
    loaded = Caps.from_dict({"max_seconds": 7})
    assert isinstance(loaded.max_seconds, float)


@pytest.mark.parametrize("data", [{"max_steps": "5"}, {"max_steps": True}, {"other": 1}])
def test_from_dict_refuses_bad_data(data: dict[str, object]) -> None:
    with pytest.raises(ValueError):
        Caps.from_dict(data)
