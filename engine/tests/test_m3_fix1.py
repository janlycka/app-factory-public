"""M3 fix 1 (review findings): a paid review is kept when its call crosses a cap; symlinked
rule files are neither read nor written; a decision's history row is written before the
file; seeding happens once per record and a partial seed is completed; learn makes no
second learner call when its rule file is broken; client keys never enter an
`InvalidRuleError`."""

import dataclasses
import sqlite3
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pytest

from app_factory import nodes, rulebook
from app_factory.config import Settings
from app_factory.errors import CapReachedError, EngineError, InvalidRuleError, RuleNotFoundError
from app_factory.record import open_record
from app_factory.rulebook import Rulebook
from app_factory.runner import Engine
from app_factory.scripted import ScriptedModels

CORRECT = {"decision": "correct", "correction": "add a title", "reason": "no title"}
HAND = """---
id: hand-001
principle: Short labels on buttons.
reason: Long ones wrap on a phone.
scope: wording
status: approved
source: {from: hand, date: 2026-12-04, kind: recorded}
---
"""


@pytest.fixture
def engine(tmp_settings: Settings) -> Iterator[Engine]:
    engine = Engine(tmp_settings)
    yield engine
    engine.close()


# --- 1. a paid review is not thrown away ---


class _Sink:
    """Budget is fine until the reviewer's call has been made, then a cap is crossed."""

    def __init__(self) -> None:
        self.paid = False

    def budget(self) -> str | None:
        return "cap:cost" if self.paid else None

    def book(self, call: Any) -> None:  # pragma: no cover - not used
        pass


class _Reviewer:
    def __init__(self, sink: _Sink) -> None:
        self.sink = sink
        self.calls = 0

    def review(self, request: Any) -> list[dict[str, Any]]:
        self.calls += 1
        self.sink.paid = True
        return [{"rule_id": "demo-001", "what": "no title", "reason": "r"}]


def _review_setup(engine: Engine, tmp_path: Path) -> tuple[dict[str, Any], nodes.Ctx, _Sink]:
    ws = engine.settings.workspaces_dir / "r-fix"
    ws.mkdir(parents=True)
    (ws / "index.html").write_text("<p>Lorem ipsum</p>")
    rules, _ = engine.rulebook.load()
    snaps = [rulebook.snapshot(r) for r in rules if rulebook.is_usable(r)]
    state = {"run_id": "r-fix", "workspace": str(ws), "plan": {"rules": snaps}}
    sink = _Sink()
    plugs = dataclasses.replace(engine.ctx.plugs, reviewer=_Reviewer(sink))
    return state, dataclasses.replace(engine.ctx, plugs=plugs), sink


def test_a_cap_crossed_by_the_review_call_keeps_its_findings(
    engine: Engine, tmp_path: Path
) -> None:
    state, ctx, sink = _review_setup(engine, tmp_path)
    at = nodes.Attempt("review", 0, 0, sink)  # type: ignore[arg-type]
    update, _goto = nodes.review(state, ctx, at)  # type: ignore[arg-type]
    findings = update["reviews"][-1]["findings"]
    assert [(f["rule_id"], f["source"]) for f in findings] == [
        ("demo-001", "model"),
        ("demo-004", "code"),
    ]
    assert ctx.plugs.reviewer.calls == 1  # type: ignore[attr-defined]


def test_a_cap_reached_before_review_stops_before_the_paid_call(
    engine: Engine, tmp_path: Path
) -> None:
    state, ctx, sink = _review_setup(engine, tmp_path)
    sink.paid = True
    at = nodes.Attempt("review", 0, 0, sink)  # type: ignore[arg-type]
    with pytest.raises(CapReachedError):
        nodes.review(state, ctx, at)  # type: ignore[arg-type]
    assert ctx.plugs.reviewer.calls == 0  # type: ignore[attr-defined]


# --- 2. symlinked rule files ---


def test_a_symlinked_rule_file_is_skipped_and_counted(tmp_path: Path) -> None:
    folder = tmp_path / "rules"
    folder.mkdir()
    outside = tmp_path / "outside-secret"
    outside.mkdir()
    (outside / "hand-001.md").write_text(HAND)
    (folder / "hand-001.md").symlink_to(outside / "hand-001.md")
    (folder / "real-001.md").write_text(HAND.replace("hand-001", "real-001"))
    (folder / "real-002.md").symlink_to(folder / "real-001.md")  # a link inside too
    rules, problems = Rulebook(folder).load()
    assert [r.id for r in rules] == ["real-001"]
    assert sorted(p.file for p in problems) == ["hand-001.md", "real-002.md"]
    assert all("outside-secret" not in str(p) for p in problems)


def test_a_symlinked_rule_file_is_neither_read_nor_written(tmp_path: Path) -> None:
    folder = tmp_path / "rules"
    folder.mkdir()
    outside = tmp_path / "outside-secret"
    outside.mkdir()
    target = outside / "hand-001.md"
    target.write_text(HAND.replace("status: approved", "status: proposed"))
    (folder / "hand-001.md").symlink_to(target)
    book = Rulebook(folder)
    with pytest.raises(RuleNotFoundError) as info:
        book.get("hand-001")
    assert "outside-secret" not in str(info.value)
    with pytest.raises(RuleNotFoundError) as info:
        book.decide("hand-001", "approve", by="t")
    assert "outside-secret" not in str(info.value)
    assert "status: proposed" in target.read_text()
    assert (folder / "hand-001.md").is_symlink()


def test_a_planted_temp_link_is_not_followed(tmp_path: Path) -> None:
    folder = tmp_path / "rules"
    folder.mkdir()
    (folder / "hand-001.md").write_text(HAND.replace("status: approved", "status: proposed"))
    victim = tmp_path / "victim.txt"
    victim.write_text("keep me")
    (folder / ".hand-001.tmp").symlink_to(victim)
    Rulebook(folder).decide("hand-001", "approve", by="t")
    assert victim.read_text() == "keep me"
    assert Rulebook(folder).get("hand-001").status == "approved"


# --- 3. a decision's history row comes first ---


def test_a_failed_file_write_leaves_the_intended_row(
    engine: Engine, monkeypatch: pytest.MonkeyPatch
) -> None:
    def boom(*_args: Any) -> None:
        raise OSError("killed")

    monkeypatch.setattr(rulebook.os, "replace", boom)
    with pytest.raises(OSError):
        engine.rulebook.decide("demo-009", "approve", by="t")
    monkeypatch.undo()
    rows = [h for h in engine.record.rule_history("demo-009") if h["decision"] != "seed"]
    assert [(h["decision"], h["status"]) for h in rows] == [("approve", "approved")]
    assert engine.rulebook.get("demo-009").status == "proposed"  # the file is the authority


# --- 4. seeding ---


def _seed_rows(path: Path) -> int:
    with sqlite3.connect(path) as conn:
        row = conn.execute("SELECT COUNT(*) FROM rule_status WHERE decision = 'seed'").fetchone()
    return int(row[0])


def test_once_seeded_never_again_even_with_every_file_deleted(tmp_path: Path) -> None:
    rec = open_record(tmp_path / "f.sqlite")
    try:
        folder = tmp_path / "rules"
        Rulebook.open(folder, rec)
        for p in folder.glob("*.md"):
            p.unlink()
        assert rulebook.seed_demo(folder, rec) == 0
        Rulebook.open(folder, rec)
        assert list(folder.glob("*.md")) == []
        assert _seed_rows(rec.path) == 13
    finally:
        rec.close()


def test_a_partial_seed_is_completed_with_the_missing_files_only(tmp_path: Path) -> None:
    rec = open_record(tmp_path / "f.sqlite")
    try:
        folder = tmp_path / "rules"
        folder.mkdir()
        demo = rulebook.demo_files()
        names = sorted(demo)
        for name in names[:3]:  # a crash after three renames, before any row
            (folder / name).write_text(demo[name])
        (folder / ".demo-004.tmp").write_text("half")
        kept = demo[names[0]] + "\nA local note.\n"
        (folder / names[0]).write_text(kept)
        assert rulebook.seed_demo(folder, rec) == 10
        assert sorted(p.name for p in folder.glob("*.md")) == names
        assert (folder / names[0]).read_text() == kept  # never overwritten
        assert not list(folder.glob(".*.tmp"))
        assert _seed_rows(rec.path) == 13
        assert rulebook.seed_demo(folder, rec) == 0
    finally:
        rec.close()


def test_a_folder_with_a_non_demo_file_is_not_seeded(tmp_path: Path) -> None:
    rec = open_record(tmp_path / "f.sqlite")
    try:
        folder = tmp_path / "rules"
        folder.mkdir()
        (folder / "hand-001.md").write_text(HAND)
        assert rulebook.seed_demo(folder, rec) == 0
        assert [p.name for p in folder.glob("*.md")] == ["hand-001.md"]
        assert _seed_rows(rec.path) == 0
    finally:
        rec.close()


# --- 5. learn with a broken learned file ---


def test_learn_with_a_broken_rule_file_stops_without_a_learner_call(engine: Engine) -> None:
    run_id = engine.start("a todo app")
    engine.answer(run_id, "spec", {"decision": "approve"}, "t")
    engine.answer(run_id, "result", CORRECT, "t")
    folder = engine.settings.rulebook_dir
    (folder / "learned-001.md").write_text("broken by hand")
    state = dict(engine.state(run_id).values)
    with pytest.raises(EngineError):
        nodes.learn(state, engine.ctx)  # type: ignore[arg-type]
    assert isinstance(engine.models, ScriptedModels)
    assert len(engine.models.calls_for("learner")) == 1
    assert sorted(p.stem for p in folder.glob("learned-*.md")) == ["learned-001"]
    with pytest.raises(EngineError):
        engine.rulebook.propose({"principle": "P"}, run_id=run_id, correction="c", reason="r")
    assert sorted(p.stem for p in folder.glob("learned-*.md")) == ["learned-001"]


# --- 6. client keys never enter InvalidRuleError ---


def test_unknown_edit_keys_are_named_fields_only(engine: Engine) -> None:
    with pytest.raises(InvalidRuleError) as info:
        engine.rulebook.decide("demo-009", "edit", by="t", reason="r", fields={"<evil>": "x"})
    assert info.value.fields == ["fields"]
    assert "evil" not in str(info.value)
    # a rule field that is not editable is named from the engine's own list
    with pytest.raises(InvalidRuleError) as info:
        engine.rulebook.decide(
            "demo-009", "edit", by="t", reason="r", fields={"<evil>": "x", "id": "z"}
        )
    assert info.value.fields == ["fields", "id"]
    assert "evil" not in str(info.value)
