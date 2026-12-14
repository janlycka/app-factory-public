"""M3 R4: review (ADR-003 section 5; section 13 items 10, 11, 13). A kept finding is
rebuilt from its rule; `what` is cut to 300 characters; a rule's `check` that matches a
workspace text file gives a `source: code` finding with no model call; files outside the
workspace are not read; the `happy` run still does one fix round and ends with no finding;
the result payload carries `scope`, `group`, `source` and `dropped`."""

from collections import Counter
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pytest

from app_factory import rulebook, scenarios
from app_factory.config import Settings
from app_factory.errors import CapReachedError
from app_factory.runner import Engine
from app_factory.scripted import ScriptedModels, say

FINDING_KEYS = {"rule_id", "what", "reason", "scope", "group", "source"}


def _snapshots(tmp_path: Path) -> list[dict[str, Any]]:
    folder = tmp_path / "rules"
    rulebook.seed_demo(folder, None)
    rules, _ = rulebook.Rulebook(folder).load()
    return [rulebook.snapshot(r) for r in rules if r.status == "approved"]


def test_a_kept_finding_is_rebuilt_from_its_rule(tmp_path: Path) -> None:
    rules = _snapshots(tmp_path)
    demo1 = next(r for r in rules if r["id"] == "demo-001")
    raw = [{"rule_id": "demo-001", "what": "x" * 1000, "reason": "the model's own reason"}]
    kept, dropped = rulebook.keep_cited(raw, rules)
    assert dropped == 0
    assert kept == [
        {
            "rule_id": "demo-001",
            "what": "x" * 300,
            "reason": demo1["reason"],
            "scope": "layout",
            "group": "taste",
            "source": "model",
        }
    ]


def test_a_finding_citing_a_screenshot_or_neither_rule_is_dropped(tmp_path: Path) -> None:
    rules = _snapshots(tmp_path)
    raw = [
        {"rule_id": "demo-006", "what": "low contrast", "reason": "r"},
        {"rule_id": "demo-007", "what": "a build step", "reason": "r"},
    ]
    assert rulebook.keep_cited(raw, rules) == ([], 2)


def _workspace(tmp_path: Path) -> Path:
    ws = tmp_path / "ws"
    ws.mkdir()
    return ws


def test_a_matching_check_gives_a_code_finding(tmp_path: Path) -> None:
    rules = _snapshots(tmp_path)
    ws = _workspace(tmp_path)
    (ws / "index.html").write_text("<p>Hello</p>")
    (ws / "sub dir").mkdir()
    (ws / "sub dir" / "über.md").write_text("Some Lorem Ipsum here")
    (ws / "z.txt").write_text("lorem ipsum again")
    found = rulebook.code_findings(ws, rules)
    assert found == [
        {
            "rule_id": "demo-004",
            "what": "matches the rule's check in sub_dir/_ber.md",
            "reason": next(r["reason"] for r in rules if r["id"] == "demo-004"),
            "scope": "wording",
            "group": "taste",
            "source": "code",
        }
    ]


def test_no_match_gives_no_finding_and_skipped_files_are_not_read(tmp_path: Path) -> None:
    rules = _snapshots(tmp_path)
    ws = _workspace(tmp_path)
    (ws / "index.html").write_text("<h1>Notes</h1>")
    (ws / ".git").mkdir()
    (ws / ".git" / "notes.txt").write_text("lorem ipsum")
    (ws / "image.png").write_bytes(b"lorem ipsum")
    (ws / "big.txt").write_text("lorem ipsum" + "x" * (256 * 1024))
    assert rulebook.code_findings(ws, rules) == []


def test_files_outside_the_workspace_are_not_read(tmp_path: Path) -> None:
    rules = _snapshots(tmp_path)
    ws = _workspace(tmp_path)
    outside = tmp_path / "outside"
    outside.mkdir()
    (outside / "secret.html").write_text("lorem ipsum")
    (ws / "link.html").symlink_to(outside / "secret.html")
    (ws / "linkdir").symlink_to(outside)
    assert rulebook.code_findings(ws, rules) == []


def test_the_budget_is_checked_between_rules(tmp_path: Path) -> None:
    rules = _snapshots(tmp_path)
    ws = _workspace(tmp_path)
    with pytest.raises(CapReachedError):
        rulebook.code_findings(ws, rules, budget=lambda: "cap:time")


@pytest.fixture
def engine(tmp_settings: Settings) -> Iterator[Engine]:
    engine = Engine(tmp_settings)
    yield engine
    engine.close()


def test_happy_run_does_one_fix_round_and_ends_with_no_finding(engine: Engine) -> None:
    run_id = engine.start("a todo app")
    view = engine.answer(run_id, "spec", {"decision": "approve"}, "t")
    reviews = engine.state(run_id).values["reviews"]
    assert [r["round"] for r in reviews] == [0, 1]
    assert [f["rule_id"] for f in reviews[0]["findings"]] == ["demo-001"]
    first = reviews[0]["findings"][0]
    assert set(first) == FINDING_KEYS and first["source"] == "model"
    assert first["reason"] != "pages need one"  # the rule's reason, not the model's
    assert reviews[1]["findings"] == [] and reviews[1]["dropped"] == 0
    assert view.pending is not None
    assert view.pending["findings"] == [] and view.pending["dropped"] == 0


def test_a_code_finding_needs_no_model_call_and_reaches_the_payload(
    tmp_settings: Settings,
) -> None:
    replies = scenarios._happy_replies()
    for r in scenarios.ROUNDS:
        replies[f"builder:r{r}"] = say("Lorem ipsum dolor sit amet.")
    models = ScriptedModels(replies)
    plugs = scenarios.load("happy", tmp_settings.data_dir).plugs
    engine = Engine(tmp_settings, plugs=plugs, models=models)
    try:
        run_id = engine.start("a todo app")
        view = engine.answer(run_id, "spec", {"decision": "approve"}, "t")
        reviews = engine.state(run_id).values["reviews"]
        assert len(reviews) == 3  # the code finding keeps coming back: every fix round used
        for rv in reviews:
            assert ("demo-004", "code") in {(f["rule_id"], f["source"]) for f in rv["findings"]}
        roles = Counter(c.role for c in models.calls)
        assert [roles[f"reviewer:r{r}"] for r in range(3)] == [1, 1, 1]
        assert view.pending is not None
        assert view.pending["dropped"] == 0
        (code,) = [f for f in view.pending["findings"] if f["source"] == "code"]
        assert set(code) == FINDING_KEYS
        assert code["what"] == "matches the rule's check in index.html"
        assert (code["scope"], code["group"]) == ("wording", "taste")
    finally:
        engine.close()
