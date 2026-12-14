"""M3 R1: the rule file (ADR-003 section 2; section 13 items 2, 7). `Rule` validates every
field; `Rulebook.load()` returns bad files as problems naming the file and the field, never
the value; reserved names and non-matching stems are skipped; YAML is read with
`safe_load`; a written rule loads back equal; dates may be quoted or not."""

import datetime as dt
from pathlib import Path
from typing import Any

import pytest
from pydantic import ValidationError

from app_factory import rulebook
from app_factory.rulebook import Rule, Rulebook

SECRET = "zebra-quartz-77"
"""A value that must never appear in a problem."""


def _data(**over: Any) -> dict[str, Any]:
    data: dict[str, Any] = {
        "id": "demo-100",
        "principle": "A page says what it is for.",
        "reason": "Visitors are lost otherwise.",
        "example": {"project": "demo", "wrong": "bare form", "fix": "an h1"},
        "counter_example": None,
        "applies_when": "the app has a single page",
        "scope": "layout",
        "checkable_from": "diff",
        "check": None,
        "priority_note": None,
        "status": "approved",
        "source": {"from": "demo", "date": "2026-12-04", "kind": "recorded"},
    }
    data.update(over)
    return data


def _fields(exc: ValidationError) -> set[str]:
    return {str(e["loc"][0]) if e["loc"] else "" for e in exc.errors()}


def test_a_full_rule_validates_with_its_group() -> None:
    rule = Rule.model_validate(_data())
    assert rule.group == "taste"
    assert rule.source.date == dt.date(2026, 12, 4)
    assert Rule.model_validate(_data(scope="stack")).group == "house"
    assert Rule.model_validate(_data(scope=None, status="proposed")).group is None


def test_eight_scopes_in_two_groups() -> None:
    assert rulebook.TASTE_SCOPES == (
        "layout",
        "wording",
        "flows",
        "defaults",
        "visual-style",
        "components",
    )
    assert rulebook.HOUSE_SCOPES == ("stack", "known-bugs")
    for scope in (*rulebook.TASTE_SCOPES, *rulebook.HOUSE_SCOPES):
        Rule.model_validate(_data(scope=scope))
    with pytest.raises(ValidationError) as info:
        Rule.model_validate(_data(scope="colour"))
    assert _fields(info.value) == {"scope"}


@pytest.mark.parametrize(
    ("over", "field"),
    [
        ({"id": "Demo-1"}, "id"),
        ({"id": "-demo"}, "id"),
        ({"id": "a" * 65}, "id"),
        ({"principle": ""}, "principle"),
        ({"principle": "   "}, "principle"),
        ({"reason": ""}, "reason"),
        ({"checkable_from": "smell"}, "checkable_from"),
        ({"check": "(unclosed"}, "check"),
        ({"check": "a" * 201}, "check"),
        ({"status": "active"}, "status"),
        ({"source": {"from": "elsewhere", "date": "2026-12-04", "kind": "recorded"}}, "source"),
        ({"source": {"from": "demo", "date": "yesterday", "kind": "recorded"}}, "source"),
        ({"source": {"from": "demo", "date": "2026-12-04", "kind": "guessed"}}, "source"),
        ({"example": {"a": ["list"]}}, "example"),
        ({"surprise": 1}, "surprise"),
        ({"principle": "two\nlines"}, "principle"),
        ({"applies_when": "tab\there"}, "applies_when"),
        ({"id": "demo-100\n"}, "id"),
    ],
)
def test_bad_fields_are_refused_by_name(over: dict[str, Any], field: str) -> None:
    with pytest.raises(ValidationError) as info:
        Rule.model_validate(_data(**over))
    assert field in _fields(info.value)


def test_scope_is_required_unless_proposed() -> None:
    Rule.model_validate(_data(scope=None, status="proposed"))
    for status in ("approved", "retired"):
        with pytest.raises(ValidationError):
            Rule.model_validate(_data(scope=None, status=status))


def test_defaults_and_a_multiline_reason() -> None:
    data = _data(reason="I said:\nit was confusing")
    del data["checkable_from"]
    rule = Rule.model_validate(data)
    assert rule.checkable_from == "diff"
    assert rule.reason == "I said:\nit was confusing"


def _write(folder: Path, name: str, text: str) -> None:
    folder.mkdir(parents=True, exist_ok=True)
    (folder / name).write_text(text, encoding="utf-8")


GOOD = rulebook.render(Rule.model_validate(_data()))


def test_load_reads_good_files_and_names_bad_ones_without_values(tmp_path: Path) -> None:
    folder = tmp_path / "rules"
    _write(folder, "demo-100.md", GOOD)
    _write(folder, "demo-101.md", GOOD.replace("demo-100", "demo-101").replace("layout", SECRET))
    _write(folder, "demo-102.md", GOOD)  # id demo-100 in a file named demo-102
    _write(folder, "demo-103.md", "no front matter at all " + SECRET)
    _write(folder, "demo-104.md", "---\nid: [unclosed " + SECRET + "\n---\n")
    _write(folder, "demo-105.md", "---\n- a list\n---\n")
    rules, problems = Rulebook(folder).load()
    assert [r.id for r in rules] == ["demo-100"]
    by_file = {p.file: p.fields for p in problems}
    assert set(by_file) == {
        "demo-101.md",
        "demo-102.md",
        "demo-103.md",
        "demo-104.md",
        "demo-105.md",
    }
    assert by_file["demo-101.md"] == ("scope",)
    assert by_file["demo-102.md"] == ("id",)
    for p in problems:
        assert SECRET not in str(p)
        assert p.file in str(p)


def test_reserved_names_and_non_matching_stems_are_skipped(tmp_path: Path) -> None:
    folder = tmp_path / "rules"
    for name in ("CLAUDE.md", "AGENTS.md", "README.md", "Notes Here.md", "x_y.md"):
        _write(folder, name, GOOD)
    _write(folder, "demo-100.txt", GOOD)
    _write(folder, ".demo-100.tmp", GOOD)
    rules, _problems = Rulebook(folder).load()
    assert rules == []


def test_yaml_is_read_with_safe_load(tmp_path: Path) -> None:
    folder = tmp_path / "rules"
    evil = GOOD.replace(
        "principle: A page says what it is for.",
        "principle: !!python/object/apply:os.system ['touch " + str(tmp_path / "pwned") + "']",
    )
    _write(folder, "demo-100.md", evil)
    rules, problems = Rulebook(folder).load()
    assert rules == []
    assert [p.file for p in problems] == ["demo-100.md"]
    assert not (tmp_path / "pwned").exists()


def test_dates_quoted_and_unquoted(tmp_path: Path) -> None:
    folder = tmp_path / "rules"
    assert "date: 2026-12-04" in GOOD
    _write(folder, "demo-100.md", GOOD)
    _write(
        folder,
        "demo-101.md",
        GOOD.replace("demo-100", "demo-101").replace("date: 2026-12-04", "date: '2026-12-04'"),
    )
    rules, problems = Rulebook(folder).load()
    assert problems == []
    assert [r.source.date for r in rules] == [dt.date(2026, 12, 4)] * 2
    dumped = rulebook.rule_json(rules[0])
    assert dumped["source"] == {
        "from": "demo",
        "date": "2026-12-04",
        "kind": "recorded",
        "run_id": None,
    }
    assert dumped["group"] == "taste"


def test_a_written_rule_loads_back_equal(tmp_path: Path) -> None:
    folder = tmp_path / "rules"
    rule = Rule.model_validate(
        _data(
            id="learned-001",
            reason="It was: confusing!\nTwo lines, 'quotes' and # hashes",
            example={"run_id": "r-1", "correction": "add: a title"},
            check=r"(?i)lorem\s+ipsum",
            source={
                "from": "run r-1",
                "date": dt.date(2026, 12, 4),
                "kind": "recorded",
                "run_id": "r-1",
            },
        )
    )
    _write(folder, "learned-001.md", rulebook.render(rule, body="Notes kept.\n"))
    rules, problems = Rulebook(folder).load()
    assert problems == []
    assert rules == [rule]
    text = (folder / "learned-001.md").read_text()
    assert text.startswith("---\n") and text.endswith("Notes kept.\n")
