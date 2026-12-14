"""M3 R6: learn is idempotent (ADR-003 section 6; section 13 items 6, 8). A learn stage run
again for the same run writes no second rule and makes no second learner call; a missing
`propose` row is added; ids are never reused, counted from file stems."""

import sqlite3
from collections.abc import Iterator
from typing import Any

import pytest

from app_factory import nodes, rulebook
from app_factory.config import Settings
from app_factory.errors import EngineError
from app_factory.runner import Engine
from app_factory.scripted import ScriptedModels

CORRECT = {"decision": "correct", "correction": "add a title", "reason": "no title"}


@pytest.fixture
def engine(tmp_settings: Settings) -> Iterator[Engine]:
    engine = Engine(tmp_settings)
    yield engine
    engine.close()


def _learned(engine: Engine) -> list[str]:
    return sorted(p.stem for p in engine.settings.rulebook_dir.glob("learned-*.md"))


def _propose_rows(engine: Engine, rule_id: str) -> int:
    return sum(1 for h in engine.record.rule_history(rule_id) if h["decision"] == "propose")


def test_learn_run_again_writes_no_second_rule(engine: Engine) -> None:
    run_id = engine.start("a todo app")
    engine.answer(run_id, "spec", {"decision": "approve"}, "t")
    engine.answer(run_id, "result", CORRECT, "t")
    assert _learned(engine) == ["learned-001"]
    state = dict(engine.state(run_id).values)

    # a kill after the file was written: the stage runs again
    update, goto = nodes.learn(state, engine.ctx)  # type: ignore[arg-type]
    assert goto == "deliver"
    assert update["proposed_rule"]["id"] == "learned-001"
    assert _learned(engine) == ["learned-001"]
    assert isinstance(engine.models, ScriptedModels)
    assert len(engine.models.calls_for("learner")) == 1
    assert _propose_rows(engine, "learned-001") == 1
    events = [e for e in engine.record.events_after(0, run_id) if e.type == "rule_proposed"]
    assert len(events) == 1

    # a kill after the file was written but before its row: the row is added once
    with sqlite3.connect(engine.record.path) as conn:
        conn.execute("DELETE FROM rule_status WHERE rule_id = 'learned-001'")
    nodes.learn(state, engine.ctx)  # type: ignore[arg-type]
    nodes.learn(state, engine.ctx)  # type: ignore[arg-type]
    assert _propose_rows(engine, "learned-001") == 1
    assert len(engine.models.calls_for("learner")) == 1


def test_ids_are_never_reused(engine: Engine) -> None:
    book = engine.rulebook
    draft = {"principle": "Say what the page is for.", "scope": "wording"}
    first = book.propose(draft, run_id="r-a", correction="c", reason="why")
    assert first.id == "learned-001"
    book.decide("learned-001", "reject", by="t", reason="not wanted")
    second = book.propose(draft, run_id="r-b", correction="c", reason="why")
    assert second.id == "learned-002"
    # a file that does not parse still holds its number
    (engine.settings.rulebook_dir / "learned-007.md").write_text("not a rule")
    third = book.propose(draft, run_id="r-c", correction="c", reason="why")
    assert third.id == "learned-008"
    # the same run again: the same rule
    assert book.propose(draft, run_id="r-b", correction="c", reason="why").id == "learned-002"
    assert _learned(engine) == ["learned-001", "learned-002", "learned-007", "learned-008"]


def test_propose_refuses_to_overwrite_a_file(
    engine: Engine, monkeypatch: pytest.MonkeyPatch
) -> None:
    """`propose` writes `<returned rule.id>.md` and refuses a file that exists."""
    real = rulebook.proposed_from

    def other_id(draft: dict[str, Any], **kw: Any) -> rulebook.Rule:
        return real(draft, **{**kw, "rule_id": "demo-001"})

    monkeypatch.setattr(rulebook, "proposed_from", other_id)
    target = engine.settings.rulebook_dir / "demo-001.md"
    before = target.read_bytes()
    with pytest.raises(EngineError):
        engine.rulebook.propose(
            {"principle": "P", "scope": "wording"}, run_id="r-a", correction="c", reason="why"
        )
    assert target.read_bytes() == before
