"""P5 (ADR-013 section 2): a follow-up stops with "workspace changed outside the factory"
when the app's tree is dirty or its HEAD is not the app's head, and nothing in the folder
changes; a follow-up that stops after build stashes its edits (named in the stop event), the
tree is back at head and the app stays delivered; a follow-up that died before its first
checkpoint is recovered."""

import dataclasses
from collections.abc import Iterator
from pathlib import Path

import pytest

from app_factory.config import IdeasSettings, Settings
from apps_helpers import Harness, deliver_new, files, git, harness, join, workspace
from ideas_fixtures import row, write_folder

CHANGED = "workspace changed outside the factory"


@pytest.fixture
def h(tmp_settings: Settings) -> Iterator[Harness]:
    out = harness(tmp_settings)
    yield out
    join(out.engine)
    out.engine.close()


def _stop_event(h: Harness, run_id: str) -> dict[str, object]:
    (ev,) = [e for e in h.engine.record.events_after(0, run_id) if e.type == "run_stopped"]
    return ev.data


def _stopped_at_intake(h: Harness, app_id: str, ws: Path) -> None:
    before = files(ws)
    run_id = h.engine.start_follow_up(app_id, "add a dark mode", "feature")
    view = h.engine.view(run_id)
    assert view.summary.status == "stopped"
    assert view.summary.stop_reason == CHANGED
    assert [s.stage for s in view.stages] == ["intake"]
    assert _stop_event(h, run_id) == {"reason": CHANGED}  # no stash
    assert files(ws) == before
    assert git(ws, "stash", "list") == ""
    assert h.engine.app(app_id)["state"] == "delivered"


def test_a_dirty_tree_stops_the_follow_up_and_is_left_alone(h: Harness) -> None:
    app_id, _ = deliver_new(h.engine)
    ws = workspace(h.engine, app_id)
    (ws / "notes.txt").write_text("mine\n")
    _stopped_at_intake(h, app_id, ws)
    (ws / "notes.txt").unlink()
    (ws / "index.html").write_text("edited by hand\n")
    _stopped_at_intake(h, app_id, ws)


def test_a_moved_head_stops_the_follow_up(h: Harness) -> None:
    app_id, first = deliver_new(h.engine)
    ws = workspace(h.engine, app_id)
    (ws / "more.html").write_text("<p>by hand</p>\n")
    git(ws, "add", "more.html")
    git(ws, "commit", "-q", "-m", "by hand")
    moved = git(ws, "rev-parse", "HEAD")
    assert moved != h.engine.record.commit_of(first)
    _stopped_at_intake(h, app_id, ws)
    assert git(ws, "rev-parse", "HEAD") == moved


def test_a_follow_up_stopped_after_build_is_stashed(h: Harness) -> None:
    app_id, first = deliver_new(h.engine)
    ws = workspace(h.engine, app_id)
    head = h.engine.record.commit_of(first)
    before = {k: v for k, v in files(ws).items() if not k.startswith(".git")}
    h.builder.stop_after_write = True
    run_id = h.engine.start_follow_up(app_id, "add a dark mode", "feature")
    view = h.engine.view(run_id)
    assert view.waiting_for == "spec"
    view = h.engine.answer(
        run_id,
        "spec",
        {"decision": "approve", "criteria": ["c01"], "overrides": []},
        "t",
    )
    assert view.summary.status == "stopped"
    assert view.summary.stop_reason == "the build loops"
    name = f"App Factory run {run_id} stopped"
    assert _stop_event(h, run_id) == {"reason": "the build loops", "stash": name}
    assert git(ws, "rev-parse", "HEAD") == head
    assert git(ws, "status", "--porcelain") == ""
    assert {k: v for k, v in files(ws).items() if not k.startswith(".git")} == before
    assert name in git(ws, "stash", "list")
    assert "extra.html" in git(ws, "stash", "show", "--include-untracked", "--name-only")
    app = h.engine.app(app_id)
    assert app["state"] == "delivered"
    assert app["head"] == head
    # the next follow-up starts clean
    h.builder.stop_after_write = False
    again = h.engine.start_follow_up(app_id, "add a dark mode", "feature")
    assert h.engine.view(again).waiting_for == "spec"


def _outside_git(ws: Path) -> dict[str, bytes]:
    return {k: v for k, v in files(ws).items() if not k.startswith(".git")}


def test_a_follow_up_stopped_before_build_leaves_hand_edits_alone(h: Harness) -> None:
    """Milestone review, finding 4: the stash is only for a stop after build touched the
    folder; a rejected spec stashes nothing and edits made by hand stay in the tree."""
    app_id, _ = deliver_new(h.engine)
    ws = workspace(h.engine, app_id)
    run_id = h.engine.start_follow_up(app_id, "add a dark mode", "feature")
    assert h.engine.view(run_id).waiting_for == "spec"
    (ws / "notes.txt").write_text("mine\n")
    (ws / "index.html").write_text("edited by hand\n")
    before = _outside_git(ws)
    view = h.engine.answer(run_id, "spec", {"decision": "reject"}, "t")
    assert view.summary.status == "stopped"
    assert "stash" not in _stop_event(h, run_id)
    assert git(ws, "stash", "list") == ""
    assert _outside_git(ws) == before
    assert git(ws, "status", "--porcelain") != ""


def test_deliver_refuses_a_head_moved_by_hand_after_intake(h: Harness) -> None:
    """Milestone review, finding 5: a follow-up's deliver takes HEAD only when it is the
    app's head (it commits) or the run's own commit (a resumed deliver); a commit made by
    hand meanwhile stops the run, and it is not recorded as the run's."""
    app_id, _ = deliver_new(h.engine)
    ws = workspace(h.engine, app_id)
    run_id = h.engine.start_follow_up(app_id, "add a dark mode", "feature")
    view = h.engine.answer(
        run_id,
        "spec",
        {"decision": "approve", "criteria": ["c01"], "overrides": []},
        "t",
    )
    assert view.waiting_for == "result"
    git(ws, "add", "-A")
    git(ws, "commit", "-q", "--allow-empty", "-m", "by hand")
    moved = git(ws, "rev-parse", "HEAD")
    view = h.engine.answer(run_id, "result", {"decision": "accept"}, "t")
    assert view.summary.status == "stopped"
    assert view.summary.stop_reason == CHANGED
    assert git(ws, "rev-parse", "HEAD") == moved
    assert h.engine.record.commit_of(run_id) is None
    assert git(ws, "stash", "list") == ""
    assert h.engine.app(app_id)["head"] != moved


def test_a_follow_up_that_died_before_its_first_checkpoint_is_recovered(
    tmp_settings: Settings, tmp_path: Path
) -> None:
    folder = tmp_path / "ideas"
    write_folder(folder, [row(1)])
    settings = dataclasses.replace(tmp_settings, ideas=IdeasSettings(folder=folder))
    h = harness(settings)
    try:
        app_id, _ = deliver_new(h.engine)
        rec = h.engine.record
        basis = rec.follow_up_basis(app_id)
        first = h.engine._follow_up_input(basis, "fix")
        run_id = "r-20261205-dead01"
        # the row was written, then the process died before the graph's first step
        rec.create_follow_up(
            run_id,
            app_id,
            "fix the heading",
            "fix",
            h.engine.settings.caps,
            basis_run=basis["run_id"],
            first_input=first,
        )
        rec.release(run_id)
        assert not h.engine.has_checkpoint(run_id)
        # what a recompute would read changes: the basis run's spec and the app's head
        config = {"configurable": {"thread_id": basis["run_id"]}}
        spec = dict(h.engine.state(basis["run_id"]).values["spec"])
        spec.update(title="Changed later", text="A different text.")
        h.engine.graph.update_state(config, {"spec": spec})  # type: ignore[arg-type]
        rec.set_commit(basis["run_id"], "0" * 40)
        recomputed = h.engine._follow_up_input(rec.follow_up_basis(app_id), "fix")
        assert recomputed["app_spec"] != first["app_spec"]
        assert recomputed["app_head"] != first["app_head"]
        assert run_id in rec.open_idea_runs("any-source")
        assert h.engine.ideas.recover() == [run_id]
        join(h.engine)
        view = h.engine.view(run_id)
        assert view.waiting_for == "spec"  # intake checked the stored head, not the new one
        values = h.engine.state(run_id).values
        for key in ("workspace", "app_head", "app_spec", "carried", "kind"):
            assert values[key] == first[key], key
        assert values["kind"] == "fix"
        assert values["idea"] == "fix the heading"
        started = [e for e in rec.events_after(0, run_id) if e.type == "run_started"]
        assert [e.data for e in started] == [{"source": "typed", "kind": "fix"}]
        assert run_id not in rec.open_idea_runs("any-source")  # waiting now
    finally:
        join(h.engine)
        h.engine.close()


def test_engine_start_recovers_a_dead_follow_up_with_ideas_off(tmp_settings: Settings) -> None:
    """Milestone review, finding 2: a typed follow-up that died before its first checkpoint
    would block its app for good (busy) if only the ideas poll recovered it; the engine's
    start recovers it whatever the ideas source."""
    assert tmp_settings.ideas.folder is None and not tmp_settings.ideas.repo
    h = harness(tmp_settings)
    run_id = "r-20261205-dead02"
    try:
        app_id, _ = deliver_new(h.engine)
        rec = h.engine.record
        basis = rec.follow_up_basis(app_id)
        rec.create_follow_up(
            run_id,
            app_id,
            "fix the heading",
            "fix",
            h.engine.settings.caps,
            basis_run=basis["run_id"],
            first_input=h.engine._follow_up_input(basis, "fix"),
        )
        rec.release(run_id)
        assert h.engine.ideas.source is None
        assert h.engine.app(app_id)["state"] == "building"
    finally:
        join(h.engine)
        h.engine.close()
    again = harness(tmp_settings)
    try:
        join(again.engine)
        assert again.engine.view(run_id).waiting_for == "spec"
    finally:
        join(again.engine)
        again.engine.close()
