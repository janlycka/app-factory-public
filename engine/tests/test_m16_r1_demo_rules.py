"""M16 R1: the three phone demo rules (ADR-019 section 11). `demo-011` to `demo-013` ship
as package data and load with the section's fields and `status: approved`;
`rulebook.reviewable` offers all three with a screenshot, and `demo-011` and `demo-013`
(checkable from both) without one; `demo-012` (screenshot only) needs the screenshot."""

import datetime as dt
from pathlib import Path

from app_factory import rulebook
from app_factory.rulebook import Rulebook

PHONE = {
    "demo-011": {
        "principle": "Nothing overflows the screen: long content scrolls.",
        "reason": (
            "Content cut off at the edge is lost, and a debug build paints overflow as"
            " yellow and black stripes."
        ),
        "example": {
            "project": "demo",
            "wrong": "a list in a Column overflowed on a small phone",
            "fix": "the list in a ListView",
        },
        "scope": "layout",
        "checkable_from": "both",
    },
    "demo-012": {
        "principle": "The main action of a screen is at the bottom, in reach of a thumb.",
        "reason": "On a tall phone the top of the screen is out of reach of one hand.",
        "example": {
            "project": "demo",
            "wrong": "Add was a small button at the top right",
            "fix": "Add became a floating action button",
        },
        "scope": "layout",
        "checkable_from": "screenshot",
    },
    "demo-013": {
        "principle": "Anything you can tap is at least 48 by 48 dp.",
        "reason": "Smaller targets are missed by a thumb.",
        "example": {
            "project": "demo",
            "wrong": "a 24 dp delete icon",
            "fix": "an IconButton with its default 48 dp size",
        },
        "scope": "components",
        "checkable_from": "both",
    },
}
BODY = "A demo rule for phone apps, written for App Factory."


def _rules(tmp_path: Path) -> dict[str, rulebook.Rule]:
    folder = tmp_path / "rules"
    assert rulebook.seed_demo(folder, None) == 13
    rules, problems = Rulebook(folder).load()
    assert problems == []
    return {r.id: r for r in rules}


def test_the_phone_rules_load_with_their_fields(tmp_path: Path) -> None:
    rules = _rules(tmp_path)
    for rid, want in PHONE.items():
        r = rules[rid]
        assert r.status == "approved"
        assert r.principle == want["principle"]
        assert r.reason == want["reason"]
        assert r.example == want["example"]
        assert r.applies_when == "the app runs on a phone"
        assert r.scope == want["scope"]
        assert r.checkable_from == want["checkable_from"]
        assert r.check is None
        assert r.source.from_ == "demo"
        assert r.source.date == dt.date(2026, 12, 7)
        assert r.source.kind == "recorded"
        text = (tmp_path / "rules" / f"{rid}.md").read_text(encoding="utf-8")
        assert text.rstrip().endswith(BODY)


def test_reviewable_offers_them_with_and_without_a_screenshot(tmp_path: Path) -> None:
    snaps = [rulebook.snapshot(r) for r in _rules(tmp_path).values()]
    with_shot = {r["id"] for r in rulebook.reviewable(snaps, screenshot=True)}
    without = {r["id"] for r in rulebook.reviewable(snaps, screenshot=False)}
    assert set(PHONE) <= with_shot
    assert {"demo-011", "demo-013"} <= without
    assert "demo-012" not in without


def test_a_cited_phone_rule_is_kept_only_when_the_reviewer_was_shown_it(tmp_path: Path) -> None:
    snaps = [rulebook.snapshot(r) for r in _rules(tmp_path).values()]
    finding = {"rule_id": "demo-012", "what": "Add sits at the top right", "reason": "x"}
    kept, dropped = rulebook.keep_cited([finding], snaps, screenshot=True)
    assert [f["rule_id"] for f in kept] == ["demo-012"] and dropped == 0
    kept, dropped = rulebook.keep_cited([finding], snaps, screenshot=False)
    assert kept == [] and dropped == 1
