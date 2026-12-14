"""P4 (ADR-013 section 2): a follow-up builds in the app's workspace, after its own spec
approval (hard rule 1); its first input is frozen (a resume does not recompute it); shape's
message holds `<app>` and `<request>` blocks with `SHAPE_CHANGE`, a new idea's messages are
unchanged byte for byte and evaluation A's `prompt_hash` does not move; only criteria that
passed are carried, ids unchanged, listed in `carried_ids`, new ones numbered after, capped at
20, droppable at approval; deliver commits on top of the head with the cleaned kind and
request; the head moves; the builder still refuses `.git` in the app's folder."""

from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pytest
from langchain_core.messages import ToolMessage

from app_factory import eval_a, eval_a_cases, nodes, prompts
from app_factory.builder import BuiltinBuilder
from app_factory.config import Settings
from app_factory.errors import NotApprovedError
from app_factory.plugs import BuildRequest, FakePublisher
from app_factory.runner import Engine, auto_approve
from app_factory.scripted import ScriptedModels, calls, say
from app_factory.types import ModelCallRecord
from apps_helpers import THREE, Harness, deliver_new, files, git, harness, workspace

CASES = Path(__file__).resolve().parents[2] / "evals" / "a" / "cases.json"
RECORDED_HASHES = {"shape": "539b9adf", "bare": "3665a13c"}
"""Evaluation A's prompt hashes. Its round-1 rerun recorded `shape` 18883066
(`docs/evals/A-20261205-1739-full-920b2072.md`); the `shape` arm shows the taste rules, so
the three phone demo rules of M16 (ADR-019 section 11) moved it on purpose."""


@pytest.fixture
def h(tmp_settings: Settings) -> Iterator[Harness]:
    out = harness(tmp_settings)
    yield out
    out.engine.close()


def _approve_spec(engine: Engine, run_id: str, keep: list[str]) -> None:
    pending = engine.view(run_id).pending or {}
    overrides = [o["rule_id"] for o in pending["spec"].get("overrides") or []]
    view = engine.answer(
        run_id,
        "spec",
        {"decision": "approve", "criteria": keep, "overrides": overrides},
        "t",
    )
    assert view.waiting_for == "result"


def test_the_follow_up_waits_for_its_own_spec_approval_in_the_app_folder(h: Harness) -> None:
    app_id, first = deliver_new(h.engine)
    ws = workspace(h.engine, app_id)
    before = files(ws)
    run_id = h.engine.start_follow_up(app_id, "add a dark mode", "feature")
    view = h.engine.view(run_id)
    assert view.waiting_for == "spec"
    assert [s.stage for s in view.stages] == ["intake", "shape"]  # nothing built
    assert files(ws) == before
    values = h.engine.state(run_id).values
    assert Path(values["workspace"]) == ws.resolve()
    assert not (h.engine.settings.workspaces_dir / run_id).exists()  # no folder of its own
    summary = view.summary
    assert (summary.app_id, summary.kind, summary.request) == (
        app_id,
        "feature",
        "add a dark mode",
    )
    assert summary.idea == "add a dark mode"
    assert values["app_head"] == h.engine.record.commit_of(first)


def test_the_first_input_is_frozen(h: Harness, monkeypatch: pytest.MonkeyPatch) -> None:
    app_id, first = deliver_new(h.engine)
    run_id = h.engine.start_follow_up(app_id, "add a dark mode", "fix")
    stored = h.engine.record.first_input(run_id)
    assert stored is not None
    assert stored["app_head"] == h.engine.record.commit_of(first)
    assert stored["app_spec"] == {"title": "Scripted app", "text": "A one-page web app."}
    values = h.engine.state(run_id).values
    for key in ("workspace", "app_head", "app_spec", "carried", "kind"):
        assert values[key] == stored[key]

    def no_recompute(*args: Any, **kwargs: Any) -> Any:
        raise AssertionError("the first input was recomputed")

    monkeypatch.setattr(h.engine, "_follow_up_input", no_recompute)
    assert h.engine.resume(run_id).waiting_for == "spec"
    view = auto_approve(h.engine, run_id)
    assert view.summary.status == "delivered"


def test_shape_sees_the_app_and_the_request(h: Harness) -> None:
    app_id, _ = deliver_new(h.engine, "a todo app")
    h.engine.start_follow_up(app_id, "add a <b>dark</b> mode", "feature")
    first_call, follow_call = h.models.calls_for("shape")
    rules = eval_a.arm_rules("shape", h.engine.settings.rulebook_dir)
    # a new idea: as it always was
    assert [m.content for m in first_call.messages] == [
        m.content for m in nodes.shape_messages(rules, "a todo app")
    ]
    assert first_call.messages[0].content == prompts.SHAPE
    # a follow-up: SHAPE_CHANGE, <app>, <request>, the rules; no <idea>
    system, human = (str(m.content) for m in follow_call.messages)
    assert system == prompts.SHAPE + "\n\n" + prompts.SHAPE_CHANGE
    assert prompts.SHAPE_CHANGE.startswith(
        "This is a change to an existing app. Write the spec of the change only; say what"
        " stays as it is only where the change touches it."
    )
    assert "<app>\nScripted app\n\nA one-page web app.\n</app>" in human
    assert "<request>\nadd a &lt;b&gt;dark&lt;/b&gt; mode\n</request>" in human
    assert "<rules>\n" in human
    assert "<idea>" not in human
    assert [m.content for m in follow_call.messages] == [
        m.content
        for m in nodes.shape_messages(
            rules, "add a <b>dark</b> mode", app=("Scripted app", "A one-page web app.")
        )
    ]


def test_evaluation_a_prompt_hash_does_not_move(h: Harness) -> None:
    cases, _, _ = eval_a_cases.load(CASES, h.engine.settings.rulebook_dir)
    case = next(c for c in cases if c.id == eval_a.PROMPT_CASE)
    for arm, recorded in RECORDED_HASHES.items():
        got = eval_a.prompt_hash(arm, case, h.engine.settings.rulebook_dir)  # type: ignore[arg-type]
        assert got.startswith(recorded), arm


def test_only_passed_criteria_are_carried_and_new_ones_follow(h: Harness) -> None:
    # the first run's checks pass c01 and c03; c02 fails
    app_id, _ = deliver_new(h.engine)
    run_id = h.engine.start_follow_up(app_id, "add a dark mode", "feature")
    spec = h.engine.view(run_id).pending["spec"]  # type: ignore[index]
    assert spec["carried_ids"] == ["c01", "c03"]
    assert [c["id"] for c in spec["criteria"]] == ["c01", "c03", "c04", "c05", "c06"]
    assert [c["says"] for c in spec["criteria"]] == [
        THREE[0]["says"],
        THREE[2]["says"],
        *(c["says"] for c in THREE),
    ]
    # a carried criterion can be dropped at approval like any other
    _approve_spec(h.engine, run_id, ["c03", "c04"])
    assert [c["id"] for c in h.engine.state(run_id).values["plan"]["criteria"]] == ["c03", "c04"]


def test_carried_criteria_are_capped_at_20() -> None:
    carried = [
        {"id": f"c{n:02d}", "says": f"s{n}", "steps": [], "expect": [{"visible": "h1"}]}
        for n in range(1, 19)
    ]
    new = [{**c, "id": f"c0{n}"} for n, c in enumerate(THREE, 1)]
    out = nodes.carry_criteria(carried, new, [])
    assert [c["id"] for c in out["criteria"]][-3:] == ["c18", "c19", "c20"]
    assert len(out["criteria"]) == 20
    assert out["criteria_dropped"] == [{"says": THREE[2]["says"], "reason": nodes.OVER_LIMIT}]
    assert nodes.OVER_LIMIT == "over the limit of 20 criteria"
    assert out["carried_ids"] == [f"c{n:02d}" for n in range(1, 19)]


def test_deliver_commits_on_top_of_the_head_with_the_cleaned_request(h: Harness) -> None:
    app_id, first = deliver_new(h.engine)
    ws = workspace(h.engine, app_id)
    old_head = h.engine.record.commit_of(first)
    request = "Add\x1b[31m a\tdark\n\n mode‮ please, and make the buttons bigger than now"
    run_id = h.engine.start_follow_up(app_id, request, "feature")
    view = auto_approve(h.engine, run_id)
    assert view.summary.status == "delivered"
    new_head = git(ws, "rev-parse", "HEAD")
    assert new_head != old_head
    assert git(ws, "rev-parse", "HEAD~1") == old_head
    assert h.engine.record.commit_of(run_id) == new_head
    assert h.engine.app(app_id)["head"] == new_head
    cleaned = "Add[31m a dark mode please, and make the buttons bigger than"
    assert git(ws, "log", "-1", "--format=%B").strip() == (
        f"App Factory run {run_id} (feature): {cleaned}"
    )
    assert len(cleaned) == 60
    assert nodes.clean_request(request) == cleaned


def test_a_follow_up_with_no_changes_still_commits_once(h: Harness) -> None:
    app_id, first = deliver_new(h.engine)
    ws = workspace(h.engine, app_id)
    run_id = h.engine.start_follow_up(app_id, "fix the typo", "fix")
    auto_approve(h.engine, run_id)
    assert git(ws, "rev-parse", "HEAD~1") == h.engine.record.commit_of(first)
    values = h.engine.state(run_id).values
    head = git(ws, "rev-parse", "HEAD")
    # deliver again (a resumed deliver): no second commit
    nodes.deliver(values, h.engine.ctx)  # type: ignore[arg-type]
    assert git(ws, "rev-parse", "HEAD") == head


class _Sink:
    def budget(self) -> str | None:
        return None

    def book(self, call: ModelCallRecord) -> None:
        pass


def test_the_builder_still_refuses_git_in_the_app_folder(h: Harness) -> None:
    app_id, _ = deliver_new(h.engine)
    ws = workspace(h.engine, app_id)
    assert (ws / ".git").is_dir()
    git_before = {k: v for k, v in files(ws).items() if k.startswith(".git")}
    script = ScriptedModels(
        {
            "builder:r0:s1": calls(
                ("write_file", {"path": ".git/config", "content": "x"}),
                ("write_file", {"path": ".git/hooks/pre-commit.html", "content": "x"}),
                ("write_file", {"path": ".gitignore", "content": "x"}),
            ),
            "builder:r0:s2": say("done"),
        }
    )
    outcomes: list[str] = []
    BuiltinBuilder().build(
        BuildRequest(
            run_id="r-20261205-0a0b0c",
            workspace=ws,
            spec={"title": "T", "text": "A page."},
            standards=[],
            findings=[],
            round=0,
            max_builder_calls=5,
            models=script,
            sink=_Sink(),
            run_check=lambda name: {"passed": True, "detail": ""},
            on_tool=lambda tool, outcome, ms, facts=None: outcomes.append(outcome),
        )
    )
    assert outcomes == ["refused", "refused", "refused"]
    (step2,) = script.calls_for("builder:r0:s2")
    texts = [str(m.content) for m in step2.messages if isinstance(m, ToolMessage)]
    assert all(t.startswith("refused: path:") for t in texts)
    assert {k: v for k, v in files(ws).items() if k.startswith(".git")} == git_before


def test_publish_hands_over_only_the_tree_at_the_runs_own_commit(h: Harness) -> None:
    """Hard rule 1 (milestone review, finding 1): the app's folder is shared by its runs, so
    an earlier run's publish approval does not cover a later follow-up's commit or a dirty
    tree; the publisher gets the folder only while it is exactly at the run's commit."""
    publisher = h.engine.plugs.publisher
    assert isinstance(publisher, FakePublisher)
    app_id, first = deliver_new(h.engine)
    ws = workspace(h.engine, app_id)
    h.engine.approve_publish(first, "t")
    follow = h.engine.start_follow_up(app_id, "add a dark mode", "feature")
    assert auto_approve(h.engine, follow).summary.status == "delivered"
    assert git(ws, "rev-parse", "HEAD") == h.engine.record.commit_of(follow)
    with pytest.raises(NotApprovedError):
        h.engine.publish(first)  # HEAD is the follow-up's commit
    assert publisher.calls == []
    h.engine.approve_publish(follow, "t")
    (ws / "notes.txt").write_text("by hand\n")
    with pytest.raises(NotApprovedError):
        h.engine.publish(follow)  # a dirty tree
    assert publisher.calls == []
    (ws / "notes.txt").unlink()
    h.engine.publish(follow)
    assert publisher.calls == [(follow, ws.resolve())]
