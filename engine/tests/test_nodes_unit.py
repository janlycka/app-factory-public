"""Node helpers: contained paths (hard rule 2), rounds, idempotent intake and deliver."""

import subprocess
from collections.abc import Iterator
from pathlib import Path

import pytest

from app_factory import nodes
from app_factory.caps import Caps
from app_factory.config import Settings
from app_factory.errors import WorkspaceEscapeError
from app_factory.plugs import contained_path
from app_factory.runner import Engine
from app_factory.state import RunState

RUN = "r-20261204-0a0b0c"


@pytest.fixture
def engine(tmp_settings: Settings) -> Iterator[Engine]:
    engine = Engine(tmp_settings)
    engine.record.create_run(RUN, "idea", Caps())
    yield engine
    engine.close()


def test_contained_path_refuses_escapes(tmp_path: Path) -> None:
    ws = tmp_path / "ws"
    ws.mkdir()
    (tmp_path / "outside").mkdir()
    (ws / "link").symlink_to(tmp_path / "outside")
    assert contained_path(ws, "index.html") == (ws / "index.html").resolve()
    for bad in ("../outside/x", "link/x", "/etc/passwd", "."):
        with pytest.raises(WorkspaceEscapeError):
            contained_path(ws, bad)


def test_round_of() -> None:
    state: RunState = {"run_id": RUN, "reviews": [{"round": 0}], "fix_round": 0}
    assert nodes.round_of("build", state) == 1
    assert nodes.round_of("checks", state) == 0
    assert nodes.round_of("shape", state) == 0
    assert nodes.round_of("build", {"run_id": RUN}) == 0


def test_workspace_outside_the_workspaces_folder_is_refused(engine: Engine, tmp_path: Path) -> None:
    with pytest.raises(WorkspaceEscapeError):
        nodes.workspace_of({"run_id": RUN, "workspace": str(tmp_path)}, engine.ctx)


def test_intake_and_deliver_are_idempotent(engine: Engine) -> None:
    state: RunState = {"run_id": RUN}
    update, goto = nodes.intake(state, engine.ctx)
    assert nodes.intake(state, engine.ctx) == (update, goto) and goto == "shape"
    ws = Path(update["workspace"])
    (ws / "index.html").write_text("<p>hi</p>\n")
    first, _end = nodes.deliver({"run_id": RUN, "workspace": str(ws)}, engine.ctx)
    second, _ = nodes.deliver({"run_id": RUN, "workspace": str(ws)}, engine.ctx)
    assert first == second
    assert first["delivered"]["commit"]
    count = subprocess.run(
        ["git", "rev-list", "--count", "HEAD"], cwd=ws, capture_output=True, text=True
    )
    assert count.stdout.strip() == "1"
    log = subprocess.run(
        ["git", "log", "-1", "--format=%an <%ae>"], cwd=ws, capture_output=True, text=True
    )
    assert log.stdout.strip() == "App Factory <factory@localhost>"


def test_deliver_commits_changes_on_top_of_an_existing_commit(engine: Engine) -> None:
    update, _ = nodes.intake({"run_id": RUN}, engine.ctx)
    ws = Path(update["workspace"])
    (ws / "a.txt").write_text("a\n")
    first, _ = nodes.deliver({"run_id": RUN, "workspace": str(ws)}, engine.ctx)
    (ws / "b.txt").write_text("b\n")  # a later change, made after the first commit
    second, _ = nodes.deliver({"run_id": RUN, "workspace": str(ws)}, engine.ctx)
    assert second["delivered"]["commit"] != first["delivered"]["commit"]
    tracked = subprocess.run(
        ["git", "ls-files"], cwd=ws, capture_output=True, text=True, check=True
    ).stdout.split()
    assert tracked == ["README.md", "a.txt", "b.txt"]  # M19: deliver writes the README
    status = subprocess.run(
        ["git", "status", "--porcelain"], cwd=ws, capture_output=True, text=True, check=True
    )
    assert status.stdout == ""
    third, _ = nodes.deliver({"run_id": RUN, "workspace": str(ws)}, engine.ctx)
    assert third == second  # no changes: no new commit
