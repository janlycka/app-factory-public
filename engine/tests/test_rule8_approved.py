"""M3 R9, hard rule 8 (approved only; ADR-003 section 8). Only `approved` rules are used:
proposed (`demo-009`, `extra-001`) and retired (`demo-010`) rules are not in `plan.rules`,
not in the reviewer's prompt, their findings are dropped, and a proposed rule's `check`
never fires. Each test goes red under `off_rule8_approved` (`rulebook.is_usable` always
true). The tests use their own rulebook: the demo rules plus `extra-001`, proposed, whose
check matches the scripted page."""

import dataclasses
import re
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pytest

from app_factory import rulebook
from app_factory.config import Settings
from app_factory.runner import Engine
from app_factory.scripted import ScriptedModels

UNUSABLE = {"demo-009", "demo-010", "extra-001"}
EXTRA = """---
id: extra-001
principle: The page names the round it was built in.
reason: A proposed rule whose check matches the scripted page.
scope: layout
checkable_from: diff
check: Page built in round
status: proposed
source: {from: hand, date: 2026-12-04, kind: recorded}
---
"""


@pytest.fixture
def engine(tmp_settings: Settings, tmp_path: Path) -> Iterator[Engine]:
    folder = tmp_path / "own-rulebook"
    rulebook.seed_demo(folder, None)
    (folder / "extra-001.md").write_text(EXTRA)
    engine = Engine(dataclasses.replace(tmp_settings, rulebook_dir=folder))
    yield engine
    engine.close()


def _to_result(engine: Engine) -> dict[str, Any]:
    run_id = engine.start("a todo app")
    engine.answer(run_id, "spec", {"decision": "approve"}, "t")
    return dict(engine.state(run_id).values)


def _snapshots(engine: Engine) -> dict[str, dict[str, Any]]:
    rules, _ = engine.rulebook.load()
    return {r.id: rulebook.snapshot(r) for r in rules}


def test_plan_holds_no_proposed_or_retired_rule(engine: Engine) -> None:
    ids = {r["id"] for r in _to_result(engine)["plan"]["rules"]}
    # a web run: the phone-only demo-011 to demo-013 are left out too (M30, ADR-030)
    assert ids == {f"demo-{n:03d}" for n in range(1, 9)}
    assert not ids & UNUSABLE


def test_the_reviewer_prompt_names_no_unusable_rule(engine: Engine) -> None:
    _to_result(engine)
    assert isinstance(engine.models, ScriptedModels)
    for r in range(2):
        (call,) = engine.models.calls_for(f"reviewer:r{r}")
        text = "\n".join(str(m.content) for m in call.messages)
        assert set(re.findall(r"\b(?:demo|extra)-\d{3}\b", text)).isdisjoint(UNUSABLE)
        assert "demo-001" in text


def test_findings_citing_unusable_rules_are_dropped(engine: Engine) -> None:
    snaps = _snapshots(engine)
    raw = [{"rule_id": i, "what": "w", "reason": "r"} for i in sorted(UNUSABLE)]
    rules = [snaps[i] for i in sorted(UNUSABLE)]
    assert rulebook.keep_cited(raw, rules) == ([], 3)


def test_a_proposed_rules_check_never_fires(engine: Engine, tmp_path: Path) -> None:
    ws = tmp_path / "ws"
    ws.mkdir()
    (ws / "index.html").write_text("<p>Page built in round 0.</p>")
    assert rulebook.code_findings(ws, [_snapshots(engine)["extra-001"]]) == []

    values = _to_result(engine)
    cited = {f["rule_id"] for rv in values["reviews"] for f in rv["findings"]}
    assert cited == {"demo-001"}
    assert len(values["reviews"]) == 2
