"""M3 R5: the loop (scenario `learn-loop`, ADR-003 section 9). Run A is corrected with a
reason: `learned-001` is proposed, its reason is the user's words, a `rule_proposed` event
names it. Run B: the finding citing `learned-001` is dropped, no fix round. After
`Engine.decide_rule("learned-001", "approve", ...)`, run C keeps it and does a fix round."""

import dataclasses
from collections.abc import Iterator
from typing import Any

import pytest

from app_factory.config import Settings
from app_factory.runner import Engine

REASON = "I could not tell what it did"


@pytest.fixture
def engine(tmp_settings: Settings) -> Iterator[Engine]:
    engine = Engine(dataclasses.replace(tmp_settings, scenario="learn-loop"))
    yield engine
    engine.close()


def _to_result(engine: Engine) -> tuple[str, dict[str, Any]]:
    run_id = engine.start("a todo app")
    view = engine.answer(run_id, "spec", {"decision": "approve"}, "t")
    assert view.waiting_for == "result"
    return run_id, dict(engine.state(run_id).values)


def test_a_correction_becomes_a_rule_that_changes_the_next_run_once_approved(
    engine: Engine,
) -> None:
    # run A: learned-001 does not exist yet, so its finding is dropped
    run_a, values = _to_result(engine)
    assert [(r["findings"], r["dropped"]) for r in values["reviews"]] == [([], 1)]
    view = engine.answer(
        run_a, "result", {"decision": "correct", "correction": "add a title", "reason": REASON}, "t"
    )
    assert view.summary.status == "delivered"
    rule = engine.rule("learned-001")
    assert rule["status"] == "proposed"
    assert rule["reason"] == REASON
    assert rule["scope"] == "wording" and rule["group"] == "taste"
    assert rule["example"] == {"run_id": run_a, "correction": "add a title"}
    assert rule["source"]["from"] == f"run {run_a}" and rule["source"]["run_id"] == run_a
    assert [h["decision"] for h in rule["history"]] == ["propose"]
    events = [e for e in engine.record.events_after(0, run_a) if e.type == "rule_proposed"]
    assert [e.data for e in events] == [{"rule_id": "learned-001"}]
    assert engine.state(run_a).values["proposed_rule"]["id"] == "learned-001"
    assert [r["id"] for r in engine.rules(status="proposed")] == ["demo-009", "learned-001"]

    # run B: proposed, not used
    _run_b, values = _to_result(engine)
    assert "learned-001" not in [r["id"] for r in values["plan"]["rules"]]
    assert [(r["findings"], r["dropped"]) for r in values["reviews"]] == [([], 1)]

    approved = engine.decide_rule("learned-001", "approve", by="t")
    assert approved["status"] == "approved"

    # run C: the finding is kept and a fix round follows
    _run_c, values = _to_result(engine)
    reviews = values["reviews"]
    assert len(reviews) >= 2
    first = reviews[0]["findings"]
    assert [(f["rule_id"], f["source"], f["reason"]) for f in first] == [
        ("learned-001", "model", REASON)
    ]
    assert reviews[0]["dropped"] == 0
    assert reviews[-1]["findings"] == []
