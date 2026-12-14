"""M3 R3: plan fixes the rules (ADR-003 section 4; section 13 items 1, 10). `plan.rules`
holds exactly the approved rules as snapshots by id; a rule approved after `plan` does not
change that run's review, even across a kill and `factory resume`; the reviewer's prompt
holds the approved rule ids it may cite and no others."""

import re
import subprocess
import time
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pytest

from app_factory.config import Settings
from app_factory.record import open_record
from app_factory.runner import Engine
from app_factory.scripted import ScriptedModels
from proc import kill, run_factory, start_factory

# a web run: the phone-only demo-011 to demo-013 are left out (M30, ADR-030)
APPROVED = [f"demo-{n:03d}" for n in range(1, 9)]
REVIEWABLE = {
    *("demo-001", "demo-002", "demo-003", "demo-004", "demo-005", "demo-008"),
}
SNAPSHOT_KEYS = {
    "id",
    "principle",
    "reason",
    "applies_when",
    "targets",  # M30 (ADR-030)
    "scope",
    "group",
    "checkable_from",
    "check",
    "status",
}
RULE_ID = re.compile(r"\b(?:demo|learned|extra)-\d{3}\b")
EXTRA = """---
id: extra-001
principle: The page names the round it was built in.
reason: A test rule whose check matches the scripted page.
scope: layout
checkable_from: diff
check: Page built in round
status: proposed
source: {from: hand, date: 2026-12-04, kind: recorded}
---
"""


@pytest.fixture
def engine(tmp_settings: Settings) -> Iterator[Engine]:
    engine = Engine(tmp_settings)
    yield engine
    engine.close()


def _to_result(engine: Engine) -> dict[str, Any]:
    run_id = engine.start("a todo app")
    view = engine.answer(run_id, "spec", {"decision": "approve"}, "t")
    assert view.waiting_for == "result"
    return dict(engine.state(run_id).values)


def test_plan_holds_exactly_the_approved_rules(engine: Engine) -> None:
    values = _to_result(engine)
    rules = values["plan"]["rules"]
    assert [r["id"] for r in rules] == APPROVED
    for snap in rules:
        assert set(snap) == SNAPSHOT_KEYS
        assert snap["status"] == "approved"
    assert values["plan"]["standards"] == []
    demo1 = rules[0]
    assert demo1["group"] == "taste" and demo1["scope"] == "layout"


def test_reviewer_prompt_holds_the_citable_approved_ids_only(engine: Engine) -> None:
    _to_result(engine)
    assert isinstance(engine.models, ScriptedModels)
    calls = engine.models.calls_for("reviewer:r0")
    assert len(calls) == 1
    text = "\n".join(str(m.content) for m in calls[0].messages)
    assert set(RULE_ID.findall(text)) == REVIEWABLE
    assert "data" in str(calls[0].messages[0].content)


def _wait_for_build(data: Path, proc: subprocess.Popen[str]) -> str:
    deadline = time.monotonic() + 30
    while time.monotonic() < deadline:
        assert proc.poll() is None, "the engine process ended before the build"
        if (data / "factory.sqlite").exists():
            rec = open_record(data / "factory.sqlite")
            try:
                for e in rec.events_after(0):
                    if e.type == "stage_started" and e.stage == "build":
                        return e.run_id
            finally:
                rec.close()
        time.sleep(0.05)
    raise AssertionError("build never started")


def test_a_rule_approved_after_plan_does_not_change_the_run(tmp_path: Path) -> None:
    data = tmp_path / "data"
    settings = Settings.for_data_dir(data, env_file=tmp_path / ".env")
    Engine(settings).close()  # seeds the demo rulebook
    extra = settings.rulebook_dir / "extra-001.md"
    extra.write_text(EXTRA)

    slow = {"FACTORY_SCENARIO": "slow-build"}
    proc = start_factory(["run", "a todo app", "--auto-approve"], data, slow)
    try:
        run_id = _wait_for_build(data, proc)
    finally:
        kill(proc)
    # approved by hand while the run is in flight
    extra.write_text(EXTRA.replace("status: proposed", "status: approved"))
    for r in range(3):
        (data / f"gate-build-r{r}").touch()
    resumed = run_factory(["resume", run_id], data, slow)
    assert resumed.returncode == 0, resumed.stderr
    assert "waiting for result approval" in resumed.stdout

    engine = Engine(settings)
    try:
        values = engine.state(run_id).values
        assert [r["id"] for r in values["plan"]["rules"]] == APPROVED
        cited = {f["rule_id"] for rv in values["reviews"] for f in rv["findings"]}
        assert cited == {"demo-001"}
        assert len(values["reviews"]) == 2

        # the next run uses it: its check matches the scripted page
        later = _to_result(engine)
        assert "extra-001" in [r["id"] for r in later["plan"]["rules"]]
        assert "extra-001" in {f["rule_id"] for f in later["reviews"][0]["findings"]}
    finally:
        engine.close()
