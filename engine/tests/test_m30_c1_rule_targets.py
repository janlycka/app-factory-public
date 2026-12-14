"""M30 C1 (ADR-030): a rule file may carry `targets`, a list of build targets from
`criteria.TARGETS`. Absent or null means every target. An empty list or an unknown target
makes the file a problem naming `targets`, never its value. `targets` survives `render`
then `parse`, and `rule_json` carries it."""

from pathlib import Path

import pytest

from app_factory import criteria, rulebook
from app_factory.rulebook import Problem, Rule, Rulebook

RULE = """---
id: extra-001
principle: Rows have room to breathe.
reason: A test rule.
scope: layout
status: approved
source: {from: hand, date: 2026-12-12, kind: recorded}
TARGETS_LINE---
"""


def _write(folder: Path, targets_line: str) -> None:
    folder.mkdir(parents=True, exist_ok=True)
    (folder / "extra-001.md").write_text(RULE.replace("TARGETS_LINE", targets_line))


def _load(folder: Path) -> tuple[list[Rule], list[Problem]]:
    return Rulebook(folder).load()


def test_targets_absent_or_null_means_every_target(tmp_path: Path) -> None:
    _write(tmp_path / "a", "")
    _write(tmp_path / "b", "targets: null\n")
    for folder in (tmp_path / "a", tmp_path / "b"):
        rules, problems = _load(folder)
        assert problems == []
        assert rules[0].targets is None


@pytest.mark.parametrize("target", criteria.TARGETS)
def test_a_known_target_loads(tmp_path: Path, target: str) -> None:
    _write(tmp_path, f"targets: [{target}]\n")
    rules, problems = _load(tmp_path)
    assert problems == []
    assert rules[0].targets == [target]


def test_both_targets_load(tmp_path: Path) -> None:
    _write(tmp_path, "targets: [web-small, flutter-android]\n")
    rules, problems = _load(tmp_path)
    assert problems == [] and rules[0].targets == ["web-small", "flutter-android"]


@pytest.mark.parametrize(
    "line",
    [
        "targets: []\n",
        "targets: [ios-secret-value]\n",
        "targets: [web-small, ios-secret-value]\n",
        "targets: ios-secret-value\n",
        "targets: [3]\n",
    ],
)
def test_a_bad_targets_is_a_problem_naming_the_field(tmp_path: Path, line: str) -> None:
    _write(tmp_path, line)
    rules, problems = _load(tmp_path)
    assert rules == []
    assert problems == [Problem("extra-001.md", ("targets",))]
    assert "secret" not in str(problems[0])


def test_targets_survives_render_then_parse_and_rule_json_carries_it(tmp_path: Path) -> None:
    _write(tmp_path, "targets: [flutter-android]\n")
    rule = _load(tmp_path)[0][0]
    data, body = rulebook.parse(rulebook.render(rule, "body"))
    assert data["targets"] == ["flutter-android"]
    assert Rule.model_validate(data) == rule and body == "body"
    assert rulebook.rule_json(rule)["targets"] == ["flutter-android"]


def test_a_rule_without_targets_renders_as_before(tmp_path: Path) -> None:
    _write(tmp_path, "")
    rule = _load(tmp_path)[0][0]
    assert "targets" not in rulebook.render(rule)
    assert rulebook.rule_json(rule)["targets"] is None
