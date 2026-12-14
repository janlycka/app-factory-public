"""M3 R7: rule decisions (ADR-003 section 6's table; section 13 items 7, 11): allowed source
statuses, required reasons, editable fields only, scope required to approve, bad `check`
refused; one `rule_status` row per decision; atomic writes under the lock (two processes
proposing at once get `learned-001` and `learned-002`). Also the engine's rule methods and
`nearest`."""

import fcntl
import subprocess
import sys
import time
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pytest

from app_factory import rulebook
from app_factory.config import Settings
from app_factory.errors import InvalidRuleError, RuleNotFoundError, RuleStateError
from app_factory.runner import Engine

NO_SCOPE = """---
id: hand-001
principle: Short labels on buttons.
reason: Long ones wrap on a phone.
scope: null
status: proposed
source: {from: hand, date: 2026-12-04, kind: recorded}
---
My notes.
"""


@pytest.fixture
def engine(tmp_settings: Settings) -> Iterator[Engine]:
    engine = Engine(tmp_settings)
    yield engine
    engine.close()


def _rows(engine: Engine, rule_id: str) -> list[tuple[str, str, str, str]]:
    return [
        (h["decision"], h["status"], h["by"], h["reason"])
        for h in engine.record.rule_history(rule_id)
        if h["decision"] != "seed"
    ]


def test_approve_a_proposed_rule(engine: Engine) -> None:
    rule = engine.decide_rule("demo-009", "approve", by="t")
    assert rule["status"] == "approved" and rule["group"] == "taste"
    assert _rows(engine, "demo-009") == [("approve", "approved", "t", "approved")]
    assert engine.rulebook.get("demo-009").status == "approved"
    engine.decide_rule("demo-009", "retire", by="t", reason="too strict")
    assert _rows(engine, "demo-009")[-1] == ("retire", "retired", "t", "too strict")


@pytest.mark.parametrize(
    ("rule_id", "decision"),
    [
        ("demo-001", "approve"),
        ("demo-001", "edit"),
        ("demo-001", "reject"),
        ("demo-009", "retire"),
        ("demo-010", "approve"),
        ("demo-010", "retire"),
        ("demo-010", "reject"),
    ],
)
def test_decisions_from_the_wrong_status_are_refused(
    engine: Engine, rule_id: str, decision: str
) -> None:
    before = (engine.settings.rulebook_dir / f"{rule_id}.md").read_bytes()
    with pytest.raises(RuleStateError):
        engine.decide_rule(rule_id, decision, by="t", reason="because", fields={})
    assert (engine.settings.rulebook_dir / f"{rule_id}.md").read_bytes() == before
    assert _rows(engine, rule_id) == []


@pytest.mark.parametrize("decision", ["edit", "reject"])
def test_reasons_are_required(engine: Engine, decision: str) -> None:
    for reason in (None, "  "):
        with pytest.raises(InvalidRuleError) as info:
            engine.decide_rule("demo-009", decision, by="t", reason=reason, fields={})
        assert info.value.fields == ["reason"]
    with pytest.raises(InvalidRuleError):
        engine.decide_rule("demo-001", "retire", by="t")
    assert _rows(engine, "demo-009") == []


def test_reject_retires(engine: Engine) -> None:
    rule = engine.decide_rule("demo-009", "reject", by="api", reason="not my taste")
    assert rule["status"] == "retired"
    assert _rows(engine, "demo-009") == [("reject", "retired", "api", "not my taste")]


def test_unknown_rules_and_decisions(engine: Engine) -> None:
    for bad in ("nope-999", "../demo-001", "README", ""):
        with pytest.raises(RuleNotFoundError):
            engine.decide_rule(bad, "approve", by="t")
        with pytest.raises(RuleNotFoundError):
            engine.rule(bad)
    with pytest.raises(InvalidRuleError) as info:
        engine.decide_rule("demo-009", "delete", by="t", reason="x")
    assert info.value.fields == ["decision"]


def test_edit_replaces_fields_then_approves_and_keeps_the_notes(engine: Engine) -> None:
    rule = engine.decide_rule(
        "demo-009",
        "edit",
        by="t",
        reason="sharper",
        fields={"principle": "Prefer native controls.", "scope": "components", "check": "x+"},
    )
    assert rule["principle"] == "Prefer native controls."
    assert rule["status"] == "approved" and rule["check"] == "x+"
    assert rule["reason"].startswith("Native controls")  # not editable: the user's words
    text = (engine.settings.rulebook_dir / "demo-009.md").read_text()
    assert text.endswith("A demo rule for small web tools, written for App Factory.\n")
    assert _rows(engine, "demo-009") == [("edit", "approved", "t", "sharper")]
    assert not list(engine.settings.rulebook_dir.glob(".*.tmp"))


@pytest.mark.parametrize(
    ("fields", "names"),
    [
        ({"reason": "mine now"}, ["reason"]),
        ({"id": "demo-099"}, ["id"]),
        ({"status": "approved"}, ["status"]),
        ({"source": {"from": "hand"}}, ["source"]),
        ({"colour": "red"}, ["fields"]),
        ({"principle": ""}, ["principle"]),
        ({"principle": "two\nlines"}, ["principle"]),
        ({"scope": "colour"}, ["scope"]),
        ({"check": "(unclosed"}, ["check"]),
        ({"check": "a" * 201}, ["check"]),
    ],
)
def test_edit_refuses_bad_fields_by_name(
    engine: Engine, fields: dict[str, Any], names: list[str]
) -> None:
    before = (engine.settings.rulebook_dir / "demo-009.md").read_bytes()
    with pytest.raises(InvalidRuleError) as info:
        engine.decide_rule("demo-009", "edit", by="t", reason="r", fields=fields)
    assert info.value.fields == names
    for value in fields.values():
        if isinstance(value, str) and value:
            assert value not in str(info.value).removeprefix("invalid rule: ")
    assert (engine.settings.rulebook_dir / "demo-009.md").read_bytes() == before
    assert _rows(engine, "demo-009") == []


def test_scope_is_required_to_approve(engine: Engine) -> None:
    (engine.settings.rulebook_dir / "hand-001.md").write_text(NO_SCOPE)
    with pytest.raises(InvalidRuleError) as info:
        engine.decide_rule("hand-001", "approve", by="t")
    assert info.value.fields == ["scope"]
    with pytest.raises(InvalidRuleError):
        engine.decide_rule("hand-001", "edit", by="t", reason="r", fields={"principle": "P"})
    rule = engine.decide_rule("hand-001", "edit", by="t", reason="r", fields={"scope": "wording"})
    assert rule["status"] == "approved" and rule["group"] == "taste"
    assert (engine.settings.rulebook_dir / "hand-001.md").read_text().endswith("My notes.\n")


CHILD = (
    "import sys; from pathlib import Path; "
    "from app_factory.record import open_record; from app_factory.rulebook import Rulebook; "
    "rec = open_record(Path(sys.argv[1])); "
    "rule = Rulebook(Path(sys.argv[2]), rec).propose("
    "{'principle': 'P', 'scope': 'wording'}, run_id=sys.argv[3], correction='c', reason='r'); "
    "print(rule.id); rec.close()"
)


def test_two_processes_proposing_at_once_get_two_ids(engine: Engine) -> None:
    folder = engine.settings.rulebook_dir
    with open(folder / rulebook.LOCK_NAME, "a") as handle:
        fcntl.flock(handle, fcntl.LOCK_EX)  # both children wait on the lock, then race
        procs = [
            subprocess.Popen(
                [sys.executable, "-c", CHILD, str(engine.record.path), str(folder), run],
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                text=True,
            )
            for run in ("r-a", "r-b")
        ]
        time.sleep(0.5)
        assert all(p.poll() is None for p in procs), "a child did not wait for the lock"
        fcntl.flock(handle, fcntl.LOCK_UN)
    outs = []
    for p in procs:
        out, err = p.communicate(timeout=60)
        assert p.returncode == 0, err
        outs.append(out.strip())
    assert sorted(outs) == ["learned-001", "learned-002"]
    assert sorted(p.stem for p in folder.glob("learned-*.md")) == ["learned-001", "learned-002"]
    assert not list(folder.glob(".*.tmp"))


def test_engine_lists_shows_and_counts_problems(engine: Engine) -> None:
    rules = engine.rules()
    assert [r["id"] for r in rules] == [f"demo-{n:03d}" for n in range(1, 14)]
    assert all("group" in r for r in rules)
    assert [r["id"] for r in engine.rules(status="retired")] == ["demo-010"]
    proposed = engine.rules(status="proposed")
    assert [r["id"] for r in proposed] == ["demo-009"]
    assert "nearest" in proposed[0]
    with pytest.raises(InvalidRuleError):
        engine.rules(status="active")

    shown = engine.rule("demo-001")
    assert [h["decision"] for h in shown["history"]] == ["seed"]
    assert set(shown["history"][0]) == {"at", "status", "decision", "by", "reason"}
    for n in shown["nearest"]:
        assert set(n) == {"id", "principle", "status"}

    assert engine.rule_problems() == 0
    (engine.settings.rulebook_dir / "demo-011.md").write_text("broken")
    assert engine.rule_problems() == 1


def test_nearest_ranks_by_word_overlap(tmp_path: Path) -> None:
    rulebook.seed_demo(tmp_path / "r", None)
    rules, _ = rulebook.Rulebook(tmp_path / "r").load()
    target = next(r for r in rules if r.id == "demo-001")
    near = rulebook.nearest(target, rules)
    assert len(near) <= 3
    assert target not in near
    words = rulebook._words(target)
    overlaps = [len(words & rulebook._words(r)) / len(words | rulebook._words(r)) for r in near]
    assert all(o > 0 for o in overlaps)
    assert overlaps == sorted(overlaps, reverse=True)
    assert rulebook.nearest(target, [target]) == []
