"""E1 (ADR-010 section 2): cases load, validate with `validate_fixed`, hash canonically; a
changed file is refused against the lock; `freeze` writes the lock."""

import json
from pathlib import Path
from typing import Any

import pytest

from app_factory import eval_cases
from app_factory.eval_cases import CasesError, canonical_hash, freeze, load, lock_path

ROOT = Path(__file__).resolve().parents[2]
CASES = ROOT / "evals" / "c" / "cases.json"

SECRET = "zebra-secret-text"
"""Planted in ideas and criteria: no error message may repeat it."""


def _case(cid: str, size: int = 1, **over: Any) -> dict[str, Any]:
    case: dict[str, Any] = {
        "id": cid,
        "size": size,
        "idea": f"A counter. {SECRET}. Button #inc, value in #value.",
        "criteria": [
            {"says": f"has a heading {SECRET}", "expect": [{"visible": "h1"}]},
            {
                "says": "a click counts",
                "steps": [{"click": "#inc"}],
                "expect": [{"text": "#value", "contains": "1"}],
            },
        ],
    }
    case.update(over)
    return case


def _write(path: Path, cases: list[dict[str, Any]], version: int = 1) -> dict[str, Any]:
    data = {"version": version, "cases": cases}
    path.write_text(json.dumps(data, indent=2))
    return data


@pytest.fixture
def cases_file(tmp_path: Path) -> Path:
    path = tmp_path / "cases.json"
    _write(path, [_case("a-1", 1), _case("b-2", 2), _case("c-3", 3)])
    return path


def test_the_committed_case_file_loads_and_matches_its_lock() -> None:
    cases, digest, version = load(CASES)
    assert version == 1
    assert len(cases) == 9
    assert digest == lock_path(CASES).read_text().strip()
    assert digest == canonical_hash(json.loads(CASES.read_text()))
    for case in cases:
        assert case.size in eval_cases.SIZES
        assert [c["id"] for c in case.criteria] == [
            f"c{n:02d}" for n in range(1, len(case.criteria) + 1)
        ]


def test_load_returns_cases_in_file_order_with_ids_set_by_code(cases_file: Path) -> None:
    freeze(cases_file)
    cases, digest, version = load(cases_file)
    assert [c.id for c in cases] == ["a-1", "b-2", "c-3"]
    assert [c.size for c in cases] == [1, 2, 3]
    assert version == 1
    assert cases[0].criteria[0]["id"] == "c01"
    assert cases[0].criteria[1]["id"] == "c02"
    assert cases[0].criteria[1]["steps"] == [{"click": "#inc"}]
    assert digest == canonical_hash(json.loads(cases_file.read_text()))


def test_canonical_hash_ignores_key_order_and_whitespace() -> None:
    a = {"b": [1, 2], "a": {"y": "é", "x": 1}}
    b = json.loads('{ "a": {"x": 1, "y": "é"},\n "b": [1,2] }')
    assert canonical_hash(a) == canonical_hash(b)
    assert canonical_hash(a) != canonical_hash({**a, "b": [2, 1]})
    assert len(canonical_hash(a)) == 64


def test_reformatting_the_file_keeps_its_hash(cases_file: Path) -> None:
    digest = freeze(cases_file)
    data = json.loads(cases_file.read_text())
    cases_file.write_text(json.dumps(data, separators=(",", ":"), sort_keys=True))
    assert load(cases_file)[1] == digest


def test_freeze_writes_the_lock_and_returns_the_hash(cases_file: Path) -> None:
    lock = lock_path(cases_file)
    assert lock == cases_file.parent / "cases.lock"
    assert not lock.exists()
    digest = freeze(cases_file)
    assert lock.read_text().strip() == digest
    assert digest == canonical_hash(json.loads(cases_file.read_text()))


def test_a_missing_lock_is_refused_unless_not_required(cases_file: Path) -> None:
    with pytest.raises(CasesError, match="lock"):
        load(cases_file)
    cases, _, _ = load(cases_file, require_lock=False)
    assert len(cases) == 3


def test_a_changed_file_is_refused_against_the_lock(cases_file: Path) -> None:
    freeze(cases_file)
    data = json.loads(cases_file.read_text())
    data["cases"][0]["idea"] = "A different counter. Button #inc, value in #value."
    cases_file.write_text(json.dumps(data))
    with pytest.raises(CasesError, match="lock") as exc:
        load(cases_file)
    assert SECRET not in str(exc.value)
    # Freezing again accepts the new file.
    freeze(cases_file)
    assert load(cases_file)[0][0].idea.startswith("A different")


def test_freeze_refuses_an_invalid_file_and_writes_no_lock(cases_file: Path) -> None:
    _write(cases_file, [_case("a-1", size=4)])
    with pytest.raises(CasesError):
        freeze(cases_file)
    assert not lock_path(cases_file).exists()


def test_a_file_that_does_not_parse_is_refused(tmp_path: Path) -> None:
    path = tmp_path / "cases.json"
    path.write_text("{not json")
    with pytest.raises(CasesError):
        load(path, require_lock=False)
    with pytest.raises(CasesError):
        load(tmp_path / "missing.json", require_lock=False)


@pytest.mark.parametrize(
    "data",
    [
        [],
        {"cases": []},
        {"version": 1},
        {"version": "1", "cases": []},
        {"version": 1, "cases": {}},
        {"version": 1, "cases": []},
        {"version": 1, "cases": ["not a case"]},
    ],
)
def test_a_bad_shape_is_refused(tmp_path: Path, data: Any) -> None:
    path = tmp_path / "cases.json"
    path.write_text(json.dumps(data))
    with pytest.raises(CasesError):
        load(path, require_lock=False)


def _bad_criteria(n: int) -> list[dict[str, Any]]:
    return [{"says": f"item {i}", "expect": [{"visible": "h1"}]} for i in range(n)]


@pytest.mark.parametrize(
    ("over", "field"),
    [
        ({"id": "Bad_Id"}, "id"),
        ({"id": ""}, "id"),
        ({"id": "x" * 41}, "id"),
        ({"id": 7}, "id"),
        ({"size": 0}, "size"),
        ({"size": 4}, "size"),
        ({"size": "1"}, "size"),
        ({"size": True}, "size"),
        ({"idea": ""}, "idea"),
        ({"idea": "x" * 1001}, "idea"),
        ({"idea": 3}, "idea"),
        ({"criteria": _bad_criteria(1)}, "criteria"),
        ({"criteria": _bad_criteria(9)}, "criteria"),
        ({"criteria": "h1"}, "criteria"),
        ({"criteria": [{"says": SECRET, "expect": [{"visible": "//xpath"}]}]}, "criteria"),
        (
            {
                "criteria": [
                    {"says": "ok", "expect": [{"visible": "h1"}]},
                    {"says": SECRET, "expect": [{"visible": "h1"}], "js": SECRET},
                ]
            },
            "criteria",
        ),
    ],
)
def test_a_bad_case_is_refused_naming_case_and_field_never_the_text(
    tmp_path: Path, over: dict[str, Any], field: str
) -> None:
    path = tmp_path / "cases.json"
    _write(path, [_case("ok-1"), _case("bad-1", **over)])
    with pytest.raises(CasesError) as exc:
        load(path, require_lock=False)
    message = str(exc.value)
    assert field in message
    assert SECRET not in message
    if "id" not in over:
        assert "bad-1" in message


def test_missing_and_extra_case_fields_are_refused(tmp_path: Path) -> None:
    path = tmp_path / "cases.json"
    case = _case("a-1")
    del case["idea"]
    _write(path, [case])
    with pytest.raises(CasesError, match="idea"):
        load(path, require_lock=False)
    _write(path, [_case("a-1", note="extra")])
    with pytest.raises(CasesError, match="note"):
        load(path, require_lock=False)


def test_a_duplicate_id_is_refused(tmp_path: Path) -> None:
    path = tmp_path / "cases.json"
    _write(path, [_case("a-1"), _case("a-1", 2)])
    with pytest.raises(CasesError, match="a-1"):
        load(path, require_lock=False)


def test_criteria_bounds_accept_two_and_eight(tmp_path: Path) -> None:
    path = tmp_path / "cases.json"
    _write(path, [_case("a-1", criteria=_bad_criteria(2)), _case("b-1", criteria=_bad_criteria(8))])
    cases, _, _ = load(path, require_lock=False)
    assert [len(c.criteria) for c in cases] == [2, 8]
    assert cases[1].criteria[-1]["id"] == "c08"
