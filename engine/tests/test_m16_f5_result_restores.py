"""Review F5 (M16 task 4): the result approval's payload carries the run-wide
`protected_changes` (`nodes.protected_changes(state)`), so a restore in an earlier repair
round still shows as "restored 1 time" after a clean later round."""

from pathlib import Path
from types import SimpleNamespace
from typing import Any

from app_factory import nodes
from app_factory.types import RunUsage
from outside_fakes import (
    PHONE_IDEA,
    oc_phone_success,
    phone_approve,
    phone_engine,
    settings_for,
    stand_in,
)


def _ctx() -> Any:
    usage = RunUsage(cost_known_usd=0.0, unknown_calls=0)
    return SimpleNamespace(record=SimpleNamespace(usage=lambda _run_id: usage))


def test_a_restore_in_round_0_then_a_clean_round_1_counts_once() -> None:
    state: dict[str, Any] = {
        "run_id": "r-1",
        "builds": [{"round": 0, "summary": "first"}, {"round": 1, "summary": "repair"}],
        "checks": [
            {
                "round": 0,
                "passed": False,
                "items": [],
                "protected_restored": ["test/factory_criteria_test.dart"],
            },
            {"round": 1, "passed": True, "items": [], "protected_restored": []},
        ],
    }
    payload = nodes.result_payload(state, _ctx())  # type: ignore[arg-type]
    assert payload["checks"]["round"] == 1
    assert payload["protected_changes"] == 1 == nodes.protected_changes(state)  # type: ignore[arg-type]


def test_a_build_restore_in_an_earlier_round_counts_too() -> None:
    state: dict[str, Any] = {
        "run_id": "r-1",
        "builds": [{"round": 0, "protected_restored": 1}, {"round": 1}],
        "checks": [{"round": 0}, {"round": 1}],
    }
    payload = nodes.result_payload(state, _ctx())  # type: ignore[arg-type]
    assert payload["protected_changes"] == 1


def test_a_phone_run_s_result_payload_has_the_count(tmp_path: Path) -> None:
    fake = stand_in(tmp_path / "bin", [oc_phone_success()])
    engine = phone_engine(settings_for(tmp_path, fake.program))
    try:
        run_id = engine.start(PHONE_IDEA)
        view = engine.answer(run_id, "spec", phone_approve(), "t")
        assert view.waiting_for == "result"
        assert (view.pending or {})["protected_changes"] == 0
    finally:
        engine.close()
