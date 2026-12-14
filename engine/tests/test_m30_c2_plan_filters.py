"""M30 C2 and C4 (ADR-030 section 2): plan snapshots only the usable rules whose `targets`
include the run's target (or have none). A web run's `plan.rules`, and so its build
prompt, code checks and review prompt, has none of a rule limited to `flutter-android`; a
phone run's has it; a rule without `targets` is in both. The snapshot records `targets`.
C4: a scripted web run end to end never shows the reviewer demo-011 to demo-013."""

import re
from collections.abc import Iterator
from typing import Any

import pytest

from app_factory import nodes
from app_factory.config import Settings
from app_factory.runner import Engine, auto_approve
from app_factory.scripted import ScriptedModels

PHONE_DEMO = ("demo-011", "demo-012", "demo-013")
RULE = """---
id: {rid}
principle: Rows have room to breathe.
reason: A test rule.
scope: layout
checkable_from: diff
status: approved
source: {{from: hand, date: 2026-12-12, kind: recorded}}
{line}---
"""


@pytest.fixture
def engine(tmp_settings: Settings) -> Iterator[Engine]:
    Engine(tmp_settings).close()  # seeds the demo rulebook
    folder = tmp_settings.rulebook_dir
    (folder / "extra-001.md").write_text(RULE.format(rid="extra-001", line=""))
    (folder / "extra-002.md").write_text(
        RULE.format(rid="extra-002", line="targets: [flutter-android]\n")
    )
    (folder / "extra-003.md").write_text(
        RULE.format(rid="extra-003", line="targets: [web-small]\n")
    )
    engine = Engine(tmp_settings)
    yield engine
    engine.close()


def _web_values(engine: Engine) -> dict[str, Any]:
    run_id = engine.start("a todo app")
    view = engine.answer(run_id, "spec", {"decision": "approve"}, "t")
    assert view.waiting_for == "result"
    return dict(engine.state(run_id).values)


def test_a_web_run_leaves_out_the_phone_only_rules(engine: Engine) -> None:
    values = _web_values(engine)
    assert values["plan"]["target"] == "web-small"
    ids = [r["id"] for r in values["plan"]["rules"]]
    for rid in (*PHONE_DEMO, "extra-002"):
        assert rid not in ids
    assert "extra-001" in ids and "extra-003" in ids and "demo-001" in ids
    snaps = {r["id"]: r for r in values["plan"]["rules"]}
    assert snaps["extra-001"]["targets"] is None
    assert snaps["extra-003"]["targets"] == ["web-small"]
    facts = engine.record.plan_facts(values["run_id"])
    assert facts is not None and "demo-011" not in facts["rules_applied"]


def test_a_phone_run_keeps_them(engine: Engine) -> None:
    values = _web_values(engine)
    approval = {**values["spec_approval"], "target": "flutter-android"}
    update, _ = nodes.plan({**values, "spec_approval": approval}, engine.ctx)  # type: ignore[arg-type]
    plan = update["plan"]
    assert plan["target"] == "flutter-android"
    snaps = {r["id"]: r for r in plan["rules"]}
    for rid in (*PHONE_DEMO, "extra-002", "extra-001"):
        assert rid in snaps
    assert "extra-003" not in snaps
    assert snaps["demo-011"]["targets"] == ["flutter-android"]


RULE_ID = re.compile(r"\b(?:demo|extra)-\d{3}\b")


def test_a_scripted_web_run_never_shows_the_reviewer_the_phone_rules(
    tmp_settings: Settings,
) -> None:
    engine = Engine(tmp_settings)
    try:
        run_id = engine.start("a shopping list page")
        view = auto_approve(engine, run_id)
        assert view.summary.status == "delivered"
        assert isinstance(engine.models, ScriptedModels)
        reviews = [c for c in engine.models.calls if c.role.startswith("reviewer")]
        assert reviews
        shown: set[str] = set()
        for call in reviews:
            text = "\n".join(str(m.content) for m in call.messages)
            shown |= set(RULE_ID.findall(text))
            for rid in PHONE_DEMO:
                assert rid not in text
        assert "demo-001" in shown  # the reviewer was shown rules at all
        builds = [c for c in engine.models.calls if c.role.startswith("builder")]
        for call in builds:
            text = "\n".join(str(m.content) for m in call.messages)
            for rid in PHONE_DEMO:
                assert rid not in text
    finally:
        engine.close()
