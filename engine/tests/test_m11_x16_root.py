"""X16: the project root is the workspace (ADR-017 sections 4.1, 5.4; review blocker 1).

The test's workspaces sit inside a git repository with a `CLAUDE.md`, as the App Factory
repository sits above `data/workspaces/`. During the invocation the stand-in finds a
throwaway empty `.git` (not a held one), `GIT_CEILING_DIRECTORIES` set to the workspace's
parent, and `git rev-parse --show-toplevel` gives the workspace; after it deletes the
throwaway, the same command fails rather than finding the repository above. After the
invocation the throwaway is gone and a held `.git` is back."""

import subprocess
from pathlib import Path

import pytest

from app_factory import config
from app_factory.outside_builder import OutsideBuilder
from outside_fakes import Harness, StandIn, oc_success, settings_for, stand_in

PLAN = [[["git", "top"], ["look", "during"], ["rm", ".git"], ["git", "after_rm"], *oc_success()]]


def _git(cwd: Path, *args: str) -> None:
    subprocess.run(
        ["git", "-c", "user.name=t", "-c", "user.email=t@localhost",
         "-c", "commit.gpgsign=false", "-c", "core.hooksPath=/dev/null", *args],
        cwd=cwd, env=config.child_env(), capture_output=True, check=True, timeout=60,
    )  # fmt: skip


@pytest.fixture
def outer(tmp_path: Path) -> Path:
    """A repository like App Factory's, holding the data folder."""
    repo = tmp_path / "repo"
    repo.mkdir()
    (repo / "CLAUDE.md").write_text("Repository instructions an outside tool must not see.")
    _git(repo, "init", "-q")
    _git(repo, "add", "-A")
    _git(repo, "commit", "-q", "-m", "outer")
    return repo


def _run(outer: Path, tmp_path: Path, own_repo: bool) -> tuple[Harness, StandIn]:
    fake = stand_in(tmp_path / "bin", PLAN)
    h = Harness(settings_for(outer, fake.program))  # data under the repository
    if own_repo:
        (h.workspace / "old.html").write_text("old")
        _git(h.workspace, "init", "-q")
        _git(h.workspace, "add", "-A")
        _git(h.workspace, "commit", "-q", "-m", "app")
        (h.workspace / ".git" / "standin-marker").write_text("held")
    OutsideBuilder("opencode", fake.program.resolve(), h.settings).build(h.request())
    return h, fake


@pytest.mark.parametrize("own_repo", [False, True])
def test_the_workspace_is_the_project_root(outer: Path, tmp_path: Path, own_repo: bool) -> None:
    h, fake = _run(outer, tmp_path, own_repo)
    ws = h.workspace.resolve()
    seen = fake.inv(0)
    assert seen["env"]["GIT_CEILING_DIRECTORIES"] == str(ws.parent)
    notes = fake.notes(0)
    assert notes["top"] == {"code": 0, "out": str(ws)}
    during = notes["during"]
    assert during["git"] is not None and during["has_head"] is False
    assert during["marker"] is False
    assert notes["after_rm"]["code"] != 0
    assert notes["after_rm"]["out"] == ""
    if own_repo:
        assert (ws / ".git" / "standin-marker").read_text() == "held"
    else:
        assert not (ws / ".git").exists()
