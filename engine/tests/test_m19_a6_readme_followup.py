"""A6 (ADR-022 section 1): a follow-up's delivery rewrites the README from the follow-up
run (its run id, its criteria, its kind and request), while the title and the paragraph stay
the app's (the app's `new` run's spec), also after a second follow-up. The date is the
run's `created_at`, never the clock: a resume after a one-day clock jump gives the same
HEAD, no second commit and no stop, and a deliver that died before its commit writes the
same bytes. A HEAD moved by hand stops the run with WORKSPACE_CHANGED and leaves README.md
byte-identical.

Offline: the scripted model."""

import itertools
from collections.abc import Iterator
from datetime import UTC, date, datetime, timedelta
from pathlib import Path
from typing import Any, cast

import pytest

from app_factory import nodes, readme
from app_factory.config import Settings
from app_factory.record import utc_now
from app_factory.state import RunState
from apps_helpers import Harness, deliver_new, git, harness, workspace

CHANGED = "workspace changed outside the factory"
PAST = datetime(2026, 3, 14, 12, 0, tzinfo=UTC)
"""The record's clock while the runs are created: a past date, never today's, so a README
dated from the clock (not from `runs.created_at`) shows (M19 review item 3)."""


def _past_clock(h: Harness) -> None:
    """The record's clock from `PAST` on, a millisecond further at each reading, so the
    runs keep their order (the latest delivered run is found by `created_at`)."""
    ticks = itertools.count()
    h.engine.record._clock = lambda: PAST + timedelta(milliseconds=next(ticks))  # type: ignore[method-assign]


@pytest.fixture
def h(tmp_settings: Settings) -> Iterator[Harness]:
    out = harness(tmp_settings, passing=frozenset({"c01", "c03", "c04"}))
    yield out
    out.engine.close()


def _approve_spec(h: Harness, run_id: str, drop: set[str]) -> None:
    pending = (h.engine.view(run_id).pending or {})["spec"]
    answer = {
        "decision": "approve",
        "criteria": [c["id"] for c in pending["criteria"] if c["id"] not in drop],
        "overrides": [o["rule_id"] for o in pending.get("overrides") or []],
    }
    assert h.engine.answer(run_id, "spec", answer, "t").waiting_for == "result"


def _follow_up(h: Harness, app_id: str, request: str, kind: str, title: str, text: str) -> str:
    """A follow-up with its own spec, delivered: its run id."""
    h.shape["title"], h.shape["text"] = title, text
    run_id = h.engine.start_follow_up(app_id, request, kind)
    _approve_spec(h, run_id, {"c05", "c06", "c07", "c08", "c09"})
    view = h.engine.answer(run_id, "result", {"decision": "accept"}, "t")
    assert view.summary.status == "delivered", view.summary.stop_reason
    return run_id


def _section(text: str, heading: str) -> list[str]:
    lines = text.splitlines()
    start = lines.index(heading) + 1
    end = next((i for i in range(start, len(lines)) if lines[i].startswith("#")), len(lines))
    return [line for line in lines[start:end] if line.strip()]


def test_a6_a_follow_up_rewrites_the_readme_from_its_own_run(h: Harness) -> None:
    """A6: its run id, its criteria, its kind and request; the title and paragraph still
    the app's, after one follow-up and after a second."""
    _past_clock(h)
    app_id, first = deliver_new(h.engine)
    ws = workspace(h.engine, app_id)
    run_id = _follow_up(h, app_id, "add a dark mode", "feature", "Dark mode", "Add a dark mode.")
    text = git(ws, "show", "HEAD:README.md")
    assert git(ws, "rev-parse", "HEAD") == h.engine.record.commit_of(run_id)
    lines = text.splitlines()
    assert lines[0] == "# Scripted app"
    assert lines[2] == "A one-page web app."
    assert "Add a dark mode." not in text and "Dark mode" not in text
    values = h.engine.state(run_id).values
    criteria = {c["id"]: c["says"] for c in values["plan"]["criteria"]}
    assert set(criteria) == {"c01", "c03", "c04"}  # c01, c03 carried; c04 its own
    assert _section(text, "## What was checked") == [
        f"- {cid}: {criteria[cid]}" for cid in ("c01", "c03", "c04")
    ]
    made = "\n".join(_section(text, "## Made by App Factory"))
    assert run_id in made and first not in made
    summary = h.engine.record.run(run_id)
    assert summary is not None
    assert summary.created_at.date() == PAST.date()
    assert "- Date: 2026-03-14" in made.splitlines()
    assert date.today().isoformat() not in made
    assert "feature" in made and "add a dark mode" in made
    # a second follow-up: its own facts, the app's title and paragraph still
    second = _follow_up(h, app_id, "fix the colours", "fix", "Colours", "Fix the colours.")
    text = git(ws, "show", "HEAD:README.md")
    assert text.splitlines()[:3] == ["# Scripted app", "", "A one-page web app."]
    made = "\n".join(_section(text, "## Made by App Factory"))
    assert second in made and run_id not in made
    assert "fix" in made and "fix the colours" in made
    assert git(ws, "rev-list", "--count", "HEAD") == "3"


def test_a6_a_resume_after_a_clock_jump_keeps_the_head(h: Harness) -> None:
    """A6: the date is the run's `created_at`: a resumed deliver a day later keeps HEAD, makes
    no second commit and does not stop; one that died before its commit writes the same
    bytes."""
    _past_clock(h)
    app_id, _ = deliver_new(h.engine)
    ws = workspace(h.engine, app_id)
    run_id = _follow_up(h, app_id, "add a dark mode", "feature", "Dark mode", "Add a dark mode.")
    head = git(ws, "rev-parse", "HEAD")
    written = (ws / "README.md").read_bytes()
    assert b"- Date: 2026-03-14\n" in written
    assert date.today().isoformat().encode() not in written
    values = cast(RunState, dict(h.engine.state(run_id).values))
    later = utc_now() + timedelta(days=1)  # and the wall clock is today, not PAST
    h.engine.record._clock = lambda: later  # type: ignore[method-assign]
    update, goto = nodes.deliver(values, h.engine.ctx)
    assert "stop_reason" not in update and goto != "stopped"
    assert update["delivered"]["commit"] == head
    assert git(ws, "rev-parse", "HEAD") == head
    assert git(ws, "rev-list", "--count", "HEAD") == "2"
    assert (ws / "README.md").read_bytes() == written
    # the README the engine would write now is the one it wrote
    assert readme.text(nodes.readme_facts(values, h.engine.ctx)).encode() == written
    # a deliver that died after writing, before its commit: the same bytes again
    git(ws, "reset", "-q", "--soft", "HEAD~1")
    (ws / "README.md").write_text("half written")
    update, _ = nodes.deliver(values, h.engine.ctx)
    assert "stop_reason" not in update
    assert (ws / "README.md").read_bytes() == written
    assert git(ws, "rev-parse", "HEAD^{tree}") == git(ws, "rev-parse", f"{head}^{{tree}}")


def test_a6_a_head_moved_by_hand_stops_and_leaves_the_readme(h: Harness) -> None:
    """A6: a commit made by hand after intake stops the run with WORKSPACE_CHANGED;
    README.md is byte-identical."""
    app_id, _ = deliver_new(h.engine)
    ws = workspace(h.engine, app_id)
    h.shape["title"], h.shape["text"] = "Dark mode", "Add a dark mode."
    run_id = h.engine.start_follow_up(app_id, "add a dark mode", "feature")
    _approve_spec(h, run_id, set())
    git(ws, "add", "-A")
    git(ws, "commit", "-q", "--allow-empty", "-m", "by hand")
    moved = git(ws, "rev-parse", "HEAD")
    before = (ws / "README.md").read_bytes()
    view = h.engine.answer(run_id, "result", {"decision": "accept"}, "t")
    assert view.summary.status == "stopped"
    assert view.summary.stop_reason == CHANGED
    assert git(ws, "rev-parse", "HEAD") == moved
    assert (ws / "README.md").read_bytes() == before
    assert git(ws, "status", "--porcelain") == ""


def test_a6_the_follow_up_freezes_the_apps_new_spec(h: Harness) -> None:
    """A6: the paragraph's source is frozen in the follow-up's first input: the app's
    `new` run's spec text, carried from one follow-up to the next."""
    app_id, _ = deliver_new(h.engine)
    _follow_up(h, app_id, "add a dark mode", "feature", "Dark mode", "Add a dark mode.")
    h.shape["title"], h.shape["text"] = "Colours", "Fix the colours."
    run_id = h.engine.start_follow_up(app_id, "fix the colours", "fix")
    stored = cast(dict[str, Any], h.engine.record.first_input(run_id))
    assert stored["app_spec"]["text"] == "Add a dark mode."  # the last delivered spec
    assert stored["new_spec_text"] == "A one-page web app."  # the app's `new` run's
    assert h.engine.state(run_id).values["new_spec_text"] == "A one-page web app."
    # a follow-up created before M19 has none: the README falls back to `app_spec`
    values = cast(RunState, dict(h.engine.state(run_id).values))
    values.pop("new_spec_text")
    assert nodes.readme_facts(values, h.engine.ctx).spec_text == "Add a dark mode."
    assert Path(values.get("workspace", "")).is_dir()
