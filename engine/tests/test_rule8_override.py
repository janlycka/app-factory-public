"""M3 R16, hard rule 8 (ADR-006 section 3): a model only proposes an override; it takes
effect only through the user's list at the spec approval. Scenario `override`: shape
proposes `demo-001`, the user removes it, so the rule stays in `plan.rules` and the
reviewer's finding citing it is kept (a fix round). Each test goes red under
`off_rule8_override` (plan reads `spec.overrides` instead of `spec_approval.overrides`)."""

import dataclasses
from collections.abc import Iterator
from typing import Any

import pytest

from app_factory.config import Settings
from app_factory.runner import Engine


@pytest.fixture
def values(tmp_settings: Settings) -> Iterator[dict[str, Any]]:
    engine = Engine(dataclasses.replace(tmp_settings, scenario="override"))
    try:
        run_id = engine.start("a bare page, no heading")
        pending = engine.view(run_id).pending
        assert pending is not None
        assert [o["rule_id"] for o in pending["spec"]["overrides"]] == ["demo-001"]
        engine.answer(run_id, "spec", {"decision": "approve", "overrides": []}, "t")
        yield dict(engine.state(run_id).values)
    finally:
        engine.close()


def test_a_removed_override_leaves_the_rule_in_the_plan(values: dict[str, Any]) -> None:
    assert "demo-001" in [r["id"] for r in values["plan"]["rules"]]
    assert values["plan"]["overridden"] == []


def test_a_removed_override_keeps_its_finding_and_the_fix_round(values: dict[str, Any]) -> None:
    first = values["reviews"][0]
    assert [f["rule_id"] for f in first["findings"]] == ["demo-001"]
    assert first["overridden"] == 0
    assert len(values["reviews"]) == 2
