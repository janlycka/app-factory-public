"""V1: the Flutter case file (ADR-019 section 17.1). `"target": "flutter-android"` at the
top; criteria are checked by the phone rules, including "cannot pass on an empty app"; a
case field `tests` is refused (cases carry only the usual fields); the lock works as for
version 2; a file without `target` loads as `web-small` exactly as before (the version 1
and 2 files and their locks unchanged).

A reading made here (`docs/questions-for-jan.md` is the planner's): every idea of a phone
file must read as a phone app by `nodes.target_of` ("Flutter", "Android" or "phone app"),
since the engine takes a run's target from its idea; a file whose idea does not is
refused at load, not at the spec approval of its first run."""

import json
from pathlib import Path
from typing import Any

import pytest

from app_factory import config, eval_cases
from app_factory.eval_cases import CasesError

IDEA = "A water counter phone app for today, kept in memory only."


def crit(says: str, **parts: Any) -> dict[str, Any]:
    return {"says": says, "steps": parts.get("steps", []), "expect": parts["expect"]}


GOOD = [
    crit("The counter starts at zero", expect=[{"text": "glass-count", "contains": "Glasses: 0"}]),
    crit(
        "Three taps add three",
        steps=[{"click": "add-glass"}] * 3,
        expect=[{"text": "glass-count", "contains": "Glasses: 3"}],
    ),
]


def phone_file(cases: list[dict[str, Any]], **top: Any) -> dict[str, Any]:
    return {"version": 2, "target": "flutter-android", "cases": cases, **top}


def case(**kw: Any) -> dict[str, Any]:
    return {"id": "f-s2-water", "size": 2, "idea": IDEA, "criteria": GOOD, **kw}


def write(tmp_path: Path, data: dict[str, Any]) -> Path:
    path = tmp_path / "cf" / "cases.json"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data), encoding="utf-8")
    return path


def test_a_phone_file_loads_with_its_target_and_the_lock(tmp_path: Path) -> None:
    path = write(tmp_path, phone_file([case(note="what it tests")]))
    digest = eval_cases.freeze(path)
    cases, got, version = eval_cases.load(path)
    assert got == digest and version == 2
    (c,) = cases
    assert c.target == "flutter-android" == eval_cases.file_target(cases)
    assert [x["id"] for x in c.criteria] == ["c01", "c02"]
    # the lock works as for version 2
    data = json.loads(path.read_text())
    data["cases"][0]["idea"] = IDEA + " Changed."
    path.write_text(json.dumps(data))
    with pytest.raises(CasesError, match="differs from its lock"):
        eval_cases.load(path)


@pytest.mark.parametrize(
    ("criteria", "field"),
    [
        ([crit("css", expect=[{"visible": "#add"}]), GOOD[1]], "visible"),
        ([crit("css", expect=[{"visible": ".row"}]), GOOD[1]], "visible"),
        ([crit("prefix", expect=[{"count": "set-row", "equals": 1}]), GOOD[1]], "count"),
        (
            [
                crit("press", steps=[{"press": "count", "key": "Enter"}], expect=GOOD[0]["expect"]),
                GOOD[1],
            ],
            "press",
        ),
        ([crit("empty", expect=[{"absent": "error"}]), GOOD[1]], "empty app"),
        ([crit("zero", expect=[{"count": "row-", "equals": 0}]), GOOD[1]], "empty app"),
    ],
)
def test_criteria_are_checked_by_the_phone_rules(
    tmp_path: Path, criteria: list[dict[str, Any]], field: str
) -> None:
    path = write(tmp_path, phone_file([case(criteria=criteria)]))
    with pytest.raises(CasesError, match=f"case f-s2-water: .*{field}"):
        eval_cases.freeze(path)
    # the same criteria in a web file are judged by the web rules
    if field == "visible":
        web = write(tmp_path / "w", {"version": 2, "cases": [case(criteria=criteria)]})
        eval_cases.freeze(web)


def test_a_case_field_tests_is_refused(tmp_path: Path) -> None:
    path = write(tmp_path, phone_file([case(tests="void main() {}")]))
    with pytest.raises(CasesError, match="case f-s2-water: unknown field tests"):
        eval_cases.freeze(path)


def test_an_unknown_target_or_a_target_in_version_1_is_refused(tmp_path: Path) -> None:
    for top, message in (
        ({"target": "ios"}, "target: must be web-small or flutter-android"),
        ({"target": 3}, "target: must be web-small or flutter-android"),
        ({"target": "flutter-android", "version": 1}, "target: needs version 2"),
    ):
        path = write(tmp_path, phone_file([case()], **top))
        with pytest.raises(CasesError, match=message):
            eval_cases.freeze(path)


def test_a_phone_idea_must_read_as_a_phone_app(tmp_path: Path) -> None:
    idea = "A water counter for today, kept in memory only."
    path = write(tmp_path, phone_file([case(idea=idea)]))
    with pytest.raises(CasesError, match="case f-s2-water: idea: must name a phone app"):
        eval_cases.freeze(path)


def test_a_file_without_target_loads_as_web_small_as_before(tmp_path: Path) -> None:
    for name in ("c", "c2"):
        path = config.REPO_ROOT / "evals" / name / "cases.json"
        cases, digest, _ = eval_cases.load(path)  # its lock is unchanged
        assert all(c.target == "web-small" for c in cases)
        assert eval_cases.file_target(cases) == "web-small"
        assert digest == eval_cases.canonical_hash(json.loads(path.read_text()))
    # an explicit web target in version 2 is the same target
    path = write(tmp_path, {"version": 2, "target": "web-small", "cases": [case()]})
    cases, _, _ = eval_cases.load(path, require_lock=False)
    assert cases[0].target == "web-small"
