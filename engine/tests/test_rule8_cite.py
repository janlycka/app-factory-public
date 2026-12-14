"""M3 R10, hard rule 8 (cite or drop; ADR-003 section 8). Scenario `misbehave`: the round-0
reviewer cites `nope-999` (no such rule), `demo-009` (proposed) and `demo-001`; round 1
cites `nope-999` only. The first two are dropped (`dropped == 2`), and the dropped finding
of round 1 causes no fix round. Each test goes red under `off_rule8_cite`
(`rulebook.keep_cited` keeps every finding)."""

import dataclasses
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pytest

from app_factory import rulebook
from app_factory.config import Settings
from app_factory.runner import Engine


@pytest.fixture
def engine(tmp_settings: Settings) -> Iterator[Engine]:
    engine = Engine(dataclasses.replace(tmp_settings, scenario="misbehave"))
    yield engine
    engine.close()


def _to_result(engine: Engine) -> tuple[dict[str, Any], dict[str, Any]]:
    run_id = engine.start("a todo app")
    view = engine.answer(run_id, "spec", {"decision": "approve"}, "t")
    assert view.pending is not None
    return dict(engine.state(run_id).values), view.pending


def test_round_0_drops_the_two_findings_without_an_approved_rule(engine: Engine) -> None:
    values, _ = _to_result(engine)
    first = values["reviews"][0]
    assert first["dropped"] == 2
    assert [f["rule_id"] for f in first["findings"]] == ["demo-001"]


def test_dropped_findings_cause_no_fix_round(engine: Engine) -> None:
    values, _ = _to_result(engine)
    assert [r["round"] for r in values["reviews"]] == [0, 1]
    assert len(values["builds"]) == 2
    assert values["reviews"][1]["findings"] == []


def test_the_result_payload_shows_no_finding_and_one_dropped(engine: Engine) -> None:
    _, pending = _to_result(engine)
    assert pending["findings"] == []
    assert pending["dropped"] == 1


def test_keep_cited_drops_an_unknown_rule(tmp_path: Path) -> None:
    rulebook.seed_demo(tmp_path / "r", None)
    rules, _ = rulebook.Rulebook(tmp_path / "r").load()
    snaps = [rulebook.snapshot(r) for r in rules if r.status == "approved"]
    raw = [{"rule_id": "nope-999", "what": "w", "reason": "r"}]
    assert rulebook.keep_cited(raw, snaps) == ([], 1)
