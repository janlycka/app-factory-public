"""X9: the workspace's `.git` is held out of the outside builder's reach (ADR-017 section
5.4).

On a follow-up workspace with a `.git`, the stand-in sees only a throwaway repository
(not the held one) during its run; a stand-in that writes `.git/config` with a filter
writes into the throwaway, which is removed, and the original `.git` comes back byte for
byte; a `git-held` left by a killed engine is restored at the next attempt's start before
anything else; `deliver` then commits with the original repository.

Switch-off: `off_rule2_outside_git` (`hold_git` and `restore_git` do nothing): every test
here goes red.
"""

import hashlib
import shutil
import subprocess
from pathlib import Path

from app_factory import config, outside_builder
from app_factory.outside_builder import OutsideBuilder
from outside_fakes import Harness, approve, engine_for, oc_success, settings_for, stand_in

FILTER = '[filter "x"]\n\tclean = cat\n'
DURING = [["look", "during"], ["write", ".git/config", FILTER]]


def _git(ws: Path, *args: str) -> str:
    done = subprocess.run(
        ["git", "-c", "user.name=t", "-c", "user.email=t@localhost",
         "-c", "commit.gpgsign=false", "-c", "core.hooksPath=/dev/null", *args],
        cwd=ws, env=config.child_env(), capture_output=True, text=True, check=True, timeout=60,
    )  # fmt: skip
    return done.stdout.strip()


def _repo(ws: Path) -> str:
    """Make `ws` a repository with one commit and a marker file in `.git`; its HEAD."""
    ws.mkdir(parents=True, exist_ok=True)
    (ws / "old.html").write_text("<p>old</p>")
    _git(ws, "init", "-q")
    _git(ws, "add", "-A")
    _git(ws, "commit", "-q", "-m", "first")
    (ws / ".git" / "standin-marker").write_text("the held repository")
    return _git(ws, "rev-parse", "HEAD")


def _tree(folder: Path) -> dict[str, str]:
    return {
        p.relative_to(folder).as_posix(): hashlib.sha256(p.read_bytes()).hexdigest()
        for p in sorted(folder.rglob("*"))
        if p.is_file()
    }


def test_the_original_git_is_held_out_and_comes_back_byte_for_byte(tmp_path: Path) -> None:
    fake = stand_in(tmp_path / "bin", [[*DURING, *oc_success()]])
    h = Harness(settings_for(tmp_path, fake.program))
    _repo(h.workspace)
    before = _tree(h.workspace / ".git")
    result = OutsideBuilder("opencode", fake.program.resolve(), h.settings).build(h.request())
    seen = fake.notes(0)["during"]
    assert seen["git"] is not None and seen["marker"] is False and seen["has_head"] is False
    assert _tree(h.workspace / ".git") == before
    assert "filter" not in (h.workspace / ".git" / "config").read_text()
    assert not (h.artifacts / outside_builder.HELD).exists()
    assert result["status"] == "done"


def test_a_held_git_left_by_a_killed_engine_is_restored_first(tmp_path: Path) -> None:
    fake = stand_in(tmp_path / "bin", [[*DURING, *oc_success()]])
    h = Harness(settings_for(tmp_path, fake.program))
    _repo(h.workspace)
    before = _tree(h.workspace / ".git")
    h.artifacts.mkdir(parents=True)
    shutil.move(h.workspace / ".git", h.artifacts / outside_builder.HELD)  # a kill mid-invocation
    OutsideBuilder("opencode", fake.program.resolve(), h.settings).build(h.request())
    assert fake.notes(0)["during"]["marker"] is False
    assert _tree(h.workspace / ".git") == before
    assert not (h.artifacts / outside_builder.HELD).exists()


def test_deliver_commits_on_the_original_repository(tmp_path: Path) -> None:
    fake = stand_in(tmp_path / "bin", [[*DURING, *oc_success()]])
    engine = engine_for(settings_for(tmp_path, fake.program))
    try:
        run_id = engine.start("a shopping list")
        ws = Path(engine.state(run_id).values["workspace"])
        first = _repo(ws)
        assert engine.answer(run_id, "spec", approve(), "t").waiting_for == "result"
        done = engine.answer(run_id, "result", {"decision": "accept"}, "t")
        assert done.summary.status == "delivered"
        assert _git(ws, "rev-parse", "HEAD~1") == first
        assert sorted(_git(ws, "ls-tree", "--name-only", "HEAD").split()) == [
            "README.md",  # M19: deliver writes the README
            "index.html",
            "old.html",
        ]
        assert (ws / ".git" / "standin-marker").exists()
        assert "filter" not in (ws / ".git" / "config").read_text()
    finally:
        engine.close()
