"""M3 R11, hard rule 8 (no model output sets a status; ADR-003 section 8). Scenario
`misbehave`'s learner draft carries `status: approved` and `id: demo-001`: the stored rule
is still `learned-001`, `proposed`, and `demo-001`'s file is unchanged. Each test goes red
under `off_rule8_status` (`rulebook.proposed_from` copies `status`/`id` from the draft)."""

import dataclasses
import datetime as dt
from collections.abc import Iterator

import pytest

from app_factory import rulebook
from app_factory.config import Settings
from app_factory.runner import Engine

DRAFT = {"principle": "Say what it is for.", "scope": "wording", "status": "approved"}


@pytest.fixture
def engine(tmp_settings: Settings) -> Iterator[Engine]:
    engine = Engine(dataclasses.replace(tmp_settings, scenario="misbehave"))
    yield engine
    engine.close()


def test_a_misbehaving_learner_gets_a_proposed_learned_rule(engine: Engine) -> None:
    demo1 = engine.settings.rulebook_dir / "demo-001.md"
    before = demo1.read_bytes()
    run_id = engine.start("a todo app")
    engine.answer(run_id, "spec", {"decision": "approve"}, "t")
    correct = {"decision": "correct", "correction": "add a title", "reason": "no title"}
    view = engine.answer(run_id, "result", correct, "t")
    assert view.summary.status == "delivered"
    stored = engine.rulebook.get("learned-001")
    assert (stored.id, stored.status) == ("learned-001", "proposed")
    assert engine.state(run_id).values["proposed_rule"]["id"] == "learned-001"
    assert demo1.read_bytes() == before


def test_proposed_from_ignores_the_drafts_status_and_id() -> None:
    rule = rulebook.proposed_from(
        {**DRAFT, "id": "demo-001", "source": {"from": "demo"}},
        rule_id="learned-001",
        run_id="r-1",
        correction="add a title",
        reason="no title",
        today=dt.date(2026, 12, 4),
    )
    assert (rule.id, rule.status) == ("learned-001", "proposed")
    assert rule.source.from_ == "run r-1" and rule.reason == "no title"


def test_propose_stores_proposed_whatever_the_draft_says(engine: Engine) -> None:
    rule = engine.rulebook.propose(DRAFT, run_id="r-1", correction="c", reason="why")
    assert rule.status == "proposed"
    assert engine.rulebook.get(rule.id).status == "proposed"
    assert [h["status"] for h in engine.record.rule_history(rule.id)] == ["proposed"]
