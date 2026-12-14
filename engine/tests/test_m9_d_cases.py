"""M9, evaluation D: the hand-written retrieval cases and the distractor entries are well formed.

`evals/d/cases.json` holds new ideas and the demo library entries a good search should put
in its top 3; `evals/d/distractors.json` holds 170 extra entries in the demo entries' shape,
used to grow the library for a scale run. Neither may name an outside address.
"""

import json
from importlib import resources
from pathlib import Path
from typing import Any

from app_factory.outside import names_one

ROOT = Path(__file__).resolve().parents[2]
CASES = ROOT / "evals" / "d" / "cases.json"
DISTRACTORS = ROOT / "evals" / "d" / "distractors.json"


def _demo_entries() -> dict[str, dict[str, Any]]:
    folder = resources.files("app_factory") / "library_demo"
    out: dict[str, dict[str, Any]] = {}
    for item in folder.iterdir():
        if item.name.startswith("demo-") and item.name.endswith(".json"):
            entry = json.loads(item.read_text(encoding="utf-8"))
            out[entry["id"]] = entry
    return out


def _cases() -> list[dict[str, Any]]:
    return json.loads(CASES.read_text(encoding="utf-8"))


def _distractors() -> list[dict[str, Any]]:
    return json.loads(DISTRACTORS.read_text(encoding="utf-8"))


def _strings(value: Any) -> list[str]:
    if isinstance(value, str):
        return [value]
    if isinstance(value, dict):
        return [s for v in value.values() for s in _strings(v)]
    if isinstance(value, list):
        return [s for v in value for s in _strings(v)]
    return []


def test_cases_parse_with_the_case_shape() -> None:
    cases = _cases()
    assert isinstance(cases, list) and len(cases) >= 30
    for case in cases:
        assert set(case) == {"id", "idea", "expected", "note"}, case.get("id")
        assert isinstance(case["idea"], str) and case["idea"].strip()
        assert isinstance(case["note"], str) and case["note"].strip()
        assert isinstance(case["expected"], list) and len(case["expected"]) <= 3
        assert len(set(case["expected"])) == len(case["expected"]), case["id"]


def test_case_ids_are_unique() -> None:
    ids = [c["id"] for c in _cases()]
    assert len(ids) == len(set(ids))


def test_every_expected_id_is_a_demo_entry() -> None:
    demo = _demo_entries()
    assert len(demo) == 30
    for case in _cases():
        for entry_id in case["expected"]:
            assert entry_id in demo, (case["id"], entry_id)


def test_there_are_no_fit_cases() -> None:
    assert sum(1 for c in _cases() if not c["expected"]) >= 3


def test_distractors_have_the_demo_entry_shape() -> None:
    demo = _demo_entries()
    keys = set(next(iter(demo.values())))
    distractors = _distractors()
    assert len(distractors) == 170
    for i, entry in enumerate(distractors, start=1):
        assert set(entry) == keys, entry.get("id")
        assert entry["id"] == f"dist-{i:03d}"
        assert entry["source"] == "demo"
        assert entry["kind"] == "new"
        assert entry["app_id"] is None
        assert entry["rule_id"] is None
        assert entry["commit"] is None
        assert entry["wireframe"] is None or isinstance(entry["wireframe"], str)
        for field in ("title", "request", "spec", "delivered_at"):
            assert isinstance(entry[field], str) and entry[field].strip(), (entry["id"], field)
        for field in ("said", "implied", "criteria", "files"):
            assert isinstance(entry[field], list), (entry["id"], field)
            assert all(isinstance(s, str) and s for s in entry[field]), (entry["id"], field)
        assert isinstance(entry["corrections"], list)
        assert 2 <= len(entry["criteria"]) <= 4, entry["id"]
        assert 2 <= len(entry["files"]) <= 4, entry["id"]


def test_distractor_ids_are_unique_and_never_a_demo_id() -> None:
    ids = [e["id"] for e in _distractors()]
    assert len(ids) == len(set(ids))
    assert not set(ids) & set(_demo_entries())


def test_no_string_names_an_outside_address() -> None:
    for path, data in ((CASES, _cases()), (DISTRACTORS, _distractors())):
        hits = [s for s in _strings(data) if names_one(s)]
        assert hits == [], (path.name, hits)
