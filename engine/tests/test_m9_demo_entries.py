"""The demo library entries shipped with the engine are well-formed (M9)."""

import json
from pathlib import Path
from typing import Any

import pytest

import app_factory
from app_factory.outside import names_one

DEMO_DIR = Path(app_factory.__file__).parent / "library_demo"
FILES = sorted(DEMO_DIR.glob("*.json"))

STR_KEYS = ("id", "kind", "source", "title", "request", "spec", "delivered_at")
LIST_KEYS = ("said", "implied", "criteria", "files")
NULL_KEYS = ("app_id", "rule_id", "commit")
ALL_KEYS = {*STR_KEYS, *LIST_KEYS, *NULL_KEYS, "corrections", "wireframe"}
FORBIDDEN_NAMES = {"claude.md", "agents.md", "readme.md"}


def _load(path: Path) -> dict[str, Any]:
    return json.loads(path.read_text(encoding="utf-8"))


def _strings(value: Any) -> list[str]:
    if isinstance(value, str):
        return [value]
    if isinstance(value, dict):
        return [s for v in value.values() for s in _strings(v)]
    if isinstance(value, list):
        return [s for v in value for s in _strings(v)]
    return []


def test_there_are_about_thirty_entries() -> None:
    assert len(FILES) >= 25


@pytest.mark.parametrize("path", FILES, ids=lambda p: p.stem)
def test_entry_shape(path: Path) -> None:
    entry = _load(path)
    assert set(entry) == ALL_KEYS
    assert entry["id"] == path.stem
    for key in STR_KEYS:
        assert isinstance(entry[key], str) and entry[key].strip(), key
    for key in LIST_KEYS:
        assert isinstance(entry[key], list) and entry[key], key
        assert all(isinstance(s, str) and s.strip() for s in entry[key]), key
    for key in NULL_KEYS:
        assert entry[key] is None, key
    assert entry["source"] == "demo"
    assert entry["kind"] in {"new", "feature", "fix"}
    assert 400 <= len(entry["spec"]) <= 1500
    assert 3 <= len(entry["criteria"]) <= 6
    assert entry["wireframe"] is None or isinstance(entry["wireframe"], str)
    assert isinstance(entry["corrections"], list)
    for c in entry["corrections"]:
        assert set(c) == {"correction", "reason"}
        assert all(isinstance(v, str) and v.strip() for v in c.values())
    assert not {f.lower() for f in entry["files"]} & FORBIDDEN_NAMES
    assert entry["delivered_at"].startswith("2026-") and entry["delivered_at"].endswith("Z")


@pytest.mark.parametrize("path", FILES, ids=lambda p: p.stem)
def test_no_outside_address(path: Path) -> None:
    for text in _strings(_load(path)):
        assert not names_one(text), text


def test_ids_are_unique() -> None:
    ids = [_load(p)["id"] for p in FILES]
    assert len(ids) == len(set(ids))
