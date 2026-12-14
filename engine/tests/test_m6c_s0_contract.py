"""ADR-010 section 10 step 0: the contract evaluation C's builders build on. The case file
is valid and frozen; `Record.model_calls` lists a run's calls; the key lists are fixed."""

import json
from pathlib import Path

from app_factory import criteria, eval_metrics, eval_recovery
from app_factory.caps import Caps
from app_factory.config import Settings
from app_factory.eval_cases import canonical_hash
from app_factory.runner import Engine

ROOT = Path(__file__).resolve().parents[2]
CASES = ROOT / "evals" / "c" / "cases.json"


def test_the_case_file_is_valid_and_matches_its_lock() -> None:
    data = json.loads(CASES.read_text())
    assert data["version"] == 1
    cases = data["cases"]
    assert [c["size"] for c in cases].count(1) == 3
    assert [c["size"] for c in cases].count(2) == 3
    assert [c["size"] for c in cases].count(3) == 3
    assert len({c["id"] for c in cases}) == 9
    for c in cases:
        assert 2 <= len(criteria.validate_fixed(c["criteria"])) <= 8
    lock = (CASES.with_suffix(".lock")).read_text().strip()
    assert lock == canonical_hash(data)


def test_model_calls_are_listed_per_run(tmp_settings: Settings) -> None:
    engine = Engine(tmp_settings)
    try:
        run_id = engine.start("a todo app")
        calls = engine.record.model_calls(run_id)
        assert [c["role"] for c in calls] == ["shape", "overview", "layouts"]
        assert set(calls[0]) >= {"stage", "round", "attempt", "input_tokens", "cost_usd"}
        engine.record.create_run("r-other", "x", Caps())
        assert engine.record.model_calls("r-other") == []
    finally:
        engine.close()


def test_the_key_lists_are_fixed_and_unique() -> None:
    for keys in (eval_metrics.RUN_KEYS, eval_metrics.AGG_KEYS, eval_metrics.SUMMARY_KEYS):
        assert len(keys) == len(set(keys))
    assert {"complete", "coverage", "signals", "half_share"} <= set(eval_metrics.RUN_KEYS)
    assert eval_recovery.INJECTIONS == ("tool", "timeout", "kill")
