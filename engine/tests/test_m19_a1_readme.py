"""A1 to A3 (ADR-022 section 1): a delivered app's folder has `README.md` in its delivered
commit, with the parts in order (the assumptions only when there are some): the app's
title, a paragraph from the app's `new` run's spec, how to start it by target, every
criterion that passed at the last checks (and the count of those that did not, or "No
checks ran."), and "Made by App Factory" with the run id, the run's date and the round.

Offline: the scripted model; the phone run uses the stand-in outside builder, the scripted
Flutter kit and the fake model server."""

from collections.abc import Iterator
from datetime import UTC, date, datetime
from pathlib import Path
from typing import Any, cast

import pytest

from app_factory import nodes, readme
from app_factory.config import Settings
from app_factory.state import RunState
from apps_helpers import Harness, deliver_new, git, harness, workspace
from icon_fakes import phone_with_icon

HEADINGS = [
    "# Scripted app",
    "## How to start it",
    "## What was checked",
    "## What was assumed",
    "## Made by App Factory",
]


@pytest.fixture
def h(tmp_settings: Settings) -> Iterator[Harness]:
    out = harness(tmp_settings)
    yield out
    out.engine.close()


def _headings(text: str) -> list[str]:
    return [line for line in text.splitlines() if line.startswith("#")]


def _section(text: str, heading: str) -> list[str]:
    lines = text.splitlines()
    start = lines.index(heading) + 1
    end = next((i for i in range(start, len(lines)) if lines[i].startswith("#")), len(lines))
    return [line for line in lines[start:end] if line.strip()]


def _facts(**changes: Any) -> readme.Facts:
    base: dict[str, Any] = {
        "run_id": "r-20261209-abcdef",
        "title": "Scripted app",
        "spec_text": "A one-page web app.",
        "target": "web-small",
        "criteria": [
            {"id": "c01", "says": "The page has a heading"},
            {"id": "c02", "says": "Adding an item shows it"},
        ],
        "last_checks": {
            "round": 1,
            "items": [
                {"name": "criterion:c01", "passed": True},
                {"name": "criterion:c02", "passed": True},
            ],
        },
        "assumptions": ["a single static page is enough"],
        "date": "2026-12-09",
    }
    return readme.Facts(**{**base, **changes})


def test_a1_a_delivered_web_app_has_its_readme_in_the_delivered_commit(h: Harness) -> None:
    """A1: README.md is in the delivered commit, with the parts of section 1 in order; the
    title is the app's, the paragraph from the `new` run's spec."""
    past = datetime(2026, 3, 14, 23, 30, tzinfo=UTC)
    h.engine.record._clock = lambda: past  # type: ignore[method-assign]  # never today
    app_id, run_id = deliver_new(h.engine)
    ws = workspace(h.engine, app_id)
    commit = h.engine.record.commit_of(run_id)
    assert commit is not None and commit == git(ws, "rev-parse", "HEAD")
    assert "README.md" in git(ws, "ls-tree", "--name-only", commit).split()
    assert git(ws, "status", "--porcelain") == ""
    text = git(ws, "show", f"{commit}:README.md") + "\n"
    assert (ws / "README.md").read_text() == text
    app = h.engine.record.app(app_id)
    assert app is not None and app["title"] == "Scripted app"
    assert _headings(text) == HEADINGS
    lines = text.splitlines()
    assert lines[0] == "# Scripted app"
    assert lines[2] == "A one-page web app."
    assert lines[4] == "## How to start it"
    assert _section(text, "## What was assumed") == ["- a single static page is enough"]
    made = "\n".join(_section(text, "## Made by App Factory"))
    summary = h.engine.record.run(run_id)
    assert summary is not None
    assert run_id in made
    assert summary.created_at == past
    assert "- Date: 2026-03-14" in made.splitlines()  # the run's date, not the clock's
    assert date.today().isoformat() not in made
    values = h.engine.state(run_id).values
    assert f"round {values['checks'][-1]['round']}" in made
    assert "Follow-up" not in made


def test_a1_the_assumptions_part_is_left_out_when_there_are_none() -> None:
    """A1: part 5 only when there are assumptions."""
    text = readme.text(_facts(assumptions=[]))
    assert "## What was assumed" not in text
    assert _headings(text) == [h for h in HEADINGS if h != "## What was assumed"]


def test_a1_the_paragraph_is_the_first_one_cut_at_a_word() -> None:
    """A1: the spec's first paragraph, up to 600 characters, cut at a word with an ellipsis."""
    text = readme.text(_facts(spec_text="First part.\nStill first.\n\nSecond paragraph."))
    assert "First part.\nStill first.\n" in text
    assert "Second paragraph" not in text
    long = " ".join(["word"] * 300)
    para = readme.paragraph(long)
    assert len(para) <= 600 and para.endswith("word…")


def test_a2_only_passed_criteria_are_named_with_the_count_of_the_others(h: Harness) -> None:
    """A2: `- <id>: <says>` for each criterion that passed at the last checks; none that did
    not; "Not passed at the last checks: N." when some failed."""
    app_id, _ = deliver_new(h.engine)
    ws = workspace(h.engine, app_id)
    text = git(ws, "show", "HEAD:README.md")
    assert _section(text, "## What was checked") == [
        "- c01: The page has a heading",
        "- c03: No error is shown",
        "Not passed at the last checks: 1.",
    ]
    assert "c02" not in text
    assert "Adding an item" not in text


def test_a2_all_passed_and_no_checks() -> None:
    """A2: with every criterion passing, no count line; with no checks, no criterion and
    "No checks ran."."""
    text = readme.text(_facts())
    assert _section(text, "## What was checked") == [
        "- c01: The page has a heading",
        "- c02: Adding an item shows it",
    ]
    failing = _facts(
        last_checks={
            "round": 2,
            "items": [{"name": "criterion:c01", "passed": True}],  # c02 never reported
        }
    )
    assert _section(readme.text(failing), "## What was checked") == [
        "- c01: The page has a heading",
        "Not passed at the last checks: 1.",
    ]
    none = readme.text(_facts(last_checks=None))
    assert _section(none, "## What was checked") == ["No checks ran."]
    assert "- c0" not in none


def test_a2_the_facts_come_from_the_plan_and_the_last_checks(h: Harness) -> None:
    """A2: the criteria are `plan_criteria(state)`, the outcomes the last checks' items."""
    _, run_id = deliver_new(h.engine)
    values = cast(RunState, dict(h.engine.state(run_id).values))
    facts = nodes.readme_facts(values, h.engine.ctx)
    assert facts.criteria == nodes.plan_criteria(values)
    assert facts.last_checks == values.get("checks", [])[-1]
    assert facts.target == "web-small"
    no_checks = cast(RunState, {**values, "checks": []})
    assert nodes.readme_facts(no_checks, h.engine.ctx).last_checks is None


def test_a3_a_web_app_says_open_index_html(h: Harness) -> None:
    """A3: a web app's README has the `index.html` line."""
    app_id, _ = deliver_new(h.engine)
    text = git(workspace(h.engine, app_id), "show", "HEAD:README.md")
    assert _section(text, "## How to start it") == [readme.START_WEB]
    assert readme.START_WEB == "Open `index.html` in a browser. Nothing to install."
    assert "flutter" not in text.lower()


def test_a3_a_phone_app_has_the_flutter_start_lines(tmp_path: Path) -> None:
    """A3: a phone app's README has the Flutter start lines (a whole phone run)."""
    phone = phone_with_icon(tmp_path)
    try:
        view = phone.engine.answer(phone.run_id, "result", {"decision": "accept"}, "t")
        assert view.summary.status == "delivered"
        text = nodes.git(phone.ws, "show", "HEAD:README.md").stdout
        assert _section(text, "## How to start it") == [readme.START_FLUTTER]
        assert "flutter build apk --debug" in readme.START_FLUTTER
        assert "adb install -r build/app/outputs/flutter-apk/app-debug.apk" in (
            readme.START_FLUTTER
        )
        assert "index.html" not in text
        assert nodes.git(phone.ws, "status", "--porcelain").stdout == ""
    finally:
        phone.engine.close()
    assert readme.START_FLUTTER in readme.text(_facts(target="flutter-android"))
