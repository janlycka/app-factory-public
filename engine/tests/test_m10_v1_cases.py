"""V1 (ADR-016 section 2): a version 2 file loads size 4, `expect` and `note`; a version 1
file with any of them is refused; v1 loads as before (`expect` complete); a bad `expect` or
size is refused; the lock next to the file."""

import json
from pathlib import Path
from typing import Any

import pytest

from app_factory import eval_cases
from app_factory.eval_cases import CasesError, freeze, load, lock_path

ROOT = Path(__file__).resolve().parents[2]
V1_CASES = ROOT / "evals" / "c" / "cases.json"

SECRET = "zebra-secret-text"
"""Planted in ideas, criteria and notes: no error message may repeat it."""


def _case(cid: str, size: int = 1, **over: Any) -> dict[str, Any]:
    case: dict[str, Any] = {
        "id": cid,
        "size": size,
        "idea": f"A counter. {SECRET}. Button #inc, value in #value.",
        "criteria": [
            {"says": "has a heading", "expect": [{"visible": "h1"}]},
            {
                "says": "a click counts",
                "steps": [{"click": "#inc"}],
                "expect": [{"text": "#value", "contains": "1"}],
            },
        ],
    }
    case.update(over)
    return case


def _write(path: Path, cases: list[dict[str, Any]], version: int) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps({"version": version, "cases": cases}, indent=2))
    return path


def _v2(tmp_path: Path) -> Path:
    return _write(
        tmp_path / "c2" / "cases.json",
        [
            _case("big-3", 3),
            _case("big-4", 4, note=f"several views, import and export {SECRET}"),
            _case("trap-1", 1, expect="stop", note="count 2 against count 3"),
            _case("plain-2", 2, expect="complete"),
        ],
        version=2,
    )


def test_a_version_2_file_loads_size_4_expect_and_note(tmp_path: Path) -> None:
    path = _v2(tmp_path)
    digest = freeze(path)
    cases, again, version = load(path)
    assert (again, version) == (digest, 2)
    assert [c.id for c in cases] == ["big-3", "big-4", "trap-1", "plain-2"]
    assert [c.size for c in cases] == [3, 4, 1, 2]
    assert [c.expect for c in cases] == ["complete", "complete", "stop", "complete"]
    assert [c.guard for c in cases] == [False, False, True, False]
    assert cases[0].note is None
    assert cases[1].note == f"several views, import and export {SECRET}"
    assert cases[2].criteria[0]["id"] == "c01"


def test_the_lock_is_next_to_the_file(tmp_path: Path) -> None:
    path = _v2(tmp_path)
    assert lock_path(path) == tmp_path / "c2" / "cases.lock"
    digest = freeze(path)
    assert (tmp_path / "c2" / "cases.lock").read_text().strip() == digest
    # a change after the freeze is refused against that lock
    data = json.loads(path.read_text())
    data["cases"][2]["note"] = "a changed proof"
    path.write_text(json.dumps(data))
    with pytest.raises(CasesError, match="lock"):
        load(path)


@pytest.mark.parametrize(
    "over",
    [{"size": 4}, {"expect": "stop"}, {"expect": "complete"}, {"note": "what it tests"}],
)
def test_a_version_1_file_with_a_version_2_field_is_refused(
    tmp_path: Path, over: dict[str, Any]
) -> None:
    path = _write(tmp_path / "cases.json", [_case("a-1", 1), {**_case("b-1", 1), **over}], 1)
    with pytest.raises(CasesError) as err:
        freeze(path)
    assert "case b-1" in str(err.value)
    assert SECRET not in str(err.value)
    assert not lock_path(path).exists()


def test_version_1_loads_as_before_with_expect_complete(tmp_path: Path) -> None:
    cases, digest, version = load(V1_CASES)
    assert version == 1 and len(cases) == 9
    assert digest == lock_path(V1_CASES).read_text().strip()
    assert all(c.expect == "complete" and c.note is None and not c.guard for c in cases)
    path = _write(tmp_path / "cases.json", [_case("a-1", 1), _case("c-3", 3)], 1)
    freeze(path)
    small, _, v = load(path)
    assert v == 1 and [(c.size, c.expect) for c in small] == [(1, "complete"), (3, "complete")]


@pytest.mark.parametrize(
    ("over", "field"),
    [
        ({"expect": "done"}, "expect"),
        ({"expect": None}, "expect"),
        ({"expect": 1}, "expect"),
        ({"size": 5}, "size"),
        ({"size": 0}, "size"),
        ({"size": "4"}, "size"),
        ({"note": ""}, "note"),
        ({"note": f"two\nlines {SECRET}"}, "note"),
        ({"note": 7}, "note"),
        ({"note": "x" * (eval_cases.NOTE_MAX + 1)}, "note"),
        ({"hint": "no"}, "unknown field"),
    ],
)
def test_a_bad_expect_size_or_note_is_refused_in_version_2(
    tmp_path: Path, over: dict[str, Any], field: str
) -> None:
    path = _write(tmp_path / "cases.json", [{**_case("a-1", 2), **over}], 2)
    with pytest.raises(CasesError) as err:
        freeze(path)
    assert f"case a-1: {field}" in str(err.value)
    assert SECRET not in str(err.value)


@pytest.mark.parametrize("version", [0, 3])
def test_an_unknown_version_is_refused(tmp_path: Path, version: int) -> None:
    path = _write(tmp_path / "cases.json", [_case("a-1", 1)], version)
    with pytest.raises(CasesError, match="version"):
        freeze(path)
