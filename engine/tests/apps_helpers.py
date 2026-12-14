"""Shared pieces of the M7 tests (ADR-013): an engine on scripted replies whose shape proposes
three criteria and whose checker passes a chosen set of them, a delivered app, and git reads.
Offline: the scripted model, no browser, no key."""

from __future__ import annotations

import subprocess
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from app_factory import nodes, scenarios
from app_factory.config import Settings
from app_factory.errors import GuardStopError
from app_factory.plugs import (
    BuildRequest,
    FakePublisher,
    Plugs,
    ScriptedBuilder,
    ScriptedLearner,
    ScriptedReviewer,
    TableChecker,
    contained_path,
)
from app_factory.runner import Engine, auto_approve
from app_factory.scenarios_spec import CRITERIA_PROPOSED, HAPPY_SHAPE
from app_factory.scripted import Reply, ScriptedModels, structured
from app_factory.state import ShapeReply

THREE = CRITERIA_PROPOSED[:3]
"""Three valid proposals: `c01` heading, `c02` adding an item, `c03` no error."""


@dataclass
class SwitchBuilder:
    """The scripted builder; with `stop_after_write`, it writes `extra.html` and then stops
    the run as the guard would (a follow-up that stops after build touched the folder)."""

    stop_after_write: bool = False
    inner: ScriptedBuilder = field(default_factory=ScriptedBuilder)

    def build(self, req: BuildRequest) -> dict[str, Any]:
        if self.stop_after_write:
            contained_path(req.workspace, "extra.html").write_text("<p>half done</p>\n")
            raise GuardStopError("loop:file", "the build loops", "extra.html")
        return self.inner.build(req)


@dataclass
class Harness:
    engine: Engine
    models: ScriptedModels
    builder: SwitchBuilder
    shape: dict[str, Any]
    """The shape reply's arguments, read at every call: change it between runs."""


def harness(settings: Settings, *, passing: frozenset[str] = frozenset({"c01", "c03"})) -> Harness:
    replies: dict[str, Reply] = scenarios.happy_replies()
    shape: dict[str, Any] = {**HAPPY_SHAPE, "criteria": THREE}
    replies["shape"] = lambda: structured(ShapeReply, shape)
    models = ScriptedModels(replies)
    builder = SwitchBuilder()
    plugs = Plugs(
        builder=builder,
        checker=TableChecker(table=[passing]),
        reviewer=ScriptedReviewer(),
        learner=ScriptedLearner(),
        publisher=FakePublisher(),
    )
    return Harness(Engine(settings, plugs=plugs, models=models), models, builder, shape)


def deliver_new(engine: Engine, idea: str = "a todo app") -> tuple[str, str]:
    """Start a new idea and approve everything: (app id, run id)."""
    run_id = engine.start(idea)
    view = auto_approve(engine, run_id)
    assert view.summary.status == "delivered"
    app_id = engine.record.app_of(run_id)
    assert app_id is not None
    return app_id, run_id


def workspace(engine: Engine, app_id: str) -> Path:
    app = engine.record.app(app_id)
    assert app is not None
    return engine.settings.workspaces_dir / str(app["workspace"])


def git(ws: Path, *args: str) -> str:
    out = subprocess.run(
        ["git", *nodes.GIT_IDENTITY, *nodes.GIT_SAFE, *args],
        cwd=ws,
        capture_output=True,
        text=True,
        check=True,
        timeout=60,
    )
    return out.stdout.strip()


def join(engine: Engine) -> None:
    for t in engine.threads:
        t.join(timeout=30)


def files(ws: Path) -> dict[str, bytes]:
    """Every file under the folder, `.git` included, with its bytes."""
    return {str(p.relative_to(ws)): p.read_bytes() for p in sorted(ws.rglob("*")) if p.is_file()}
