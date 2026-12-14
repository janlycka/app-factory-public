"""M11 review fix 1: `recover` never deletes the workspace's real `.git`.

`outside-current.json` can outlive an invocation whose real `.git` is already back (the
booking failed, the engine died while booking) or never left (holding it failed after the
file was written). The next attempt's `recover` must then leave the repository alone: it
removes the workspace's `.git` only when `git-held` exists or the file records that a
throwaway repository was put in place (no real `.git` was there)."""

import errno
import json
import os
import subprocess
from pathlib import Path
from typing import Any

import pytest

from app_factory import config, outside_builder
from app_factory.errors import MeterError, OutsideStopError
from app_factory.outside_builder import OutsideBuilder
from app_factory.types import ModelCallRecord
from outside_fakes import Harness, oc_success, settings_for, stand_in


def _git(ws: Path, *args: str) -> str:
    done = subprocess.run(
        ["git", "-c", "user.name=t", "-c", "user.email=t@localhost",
         "-c", "commit.gpgsign=false", "-c", "core.hooksPath=/dev/null", *args],
        cwd=ws, env=config.child_env(), capture_output=True, text=True, check=True, timeout=60,
    )  # fmt: skip
    return done.stdout.strip()


def _repo(ws: Path) -> str:
    (ws / "old.html").write_text("<p>old</p>")
    _git(ws, "init", "-q")
    _git(ws, "add", "-A")
    _git(ws, "commit", "-q", "-m", "first")
    return _git(ws, "rev-parse", "HEAD")


def _progress(h: Harness, **extra: Any) -> Path:
    h.artifacts.mkdir(parents=True, exist_ok=True)
    path = h.artifacts / outside_builder.PROGRESS
    data = {"mark": "0123456789abcdef", "builder": "opencode", "round": 0, "attempt": 1,
            "invocation": 1, **extra}  # fmt: skip
    path.write_text(json.dumps(data))
    return path


def test_a_leftover_progress_file_without_held_git_keeps_the_repository(tmp_path: Path) -> None:
    h = Harness(settings_for(tmp_path))
    head = _repo(h.workspace)
    path = _progress(h)
    outside_builder.recover(h.workspace.resolve(), h.artifacts, h.request(), "opencode")
    assert (h.workspace / ".git").is_dir()
    assert _git(h.workspace, "rev-parse", "HEAD") == head
    assert not path.exists()


def test_a_progress_file_that_says_the_repository_was_held_keeps_it(tmp_path: Path) -> None:
    h = Harness(settings_for(tmp_path))
    head = _repo(h.workspace)
    _progress(h, held=True)  # held, but already put back (or the rename failed)
    outside_builder.recover(h.workspace.resolve(), h.artifacts, h.request(), "opencode")
    assert _git(h.workspace, "rev-parse", "HEAD") == head


def test_a_throwaway_repository_is_removed_when_there_was_no_real_one(tmp_path: Path) -> None:
    h = Harness(settings_for(tmp_path))
    (h.workspace / "a.html").write_text("a")
    (h.workspace / ".git").mkdir()
    (h.workspace / ".git" / "config").write_text("[core]\n")
    _progress(h, held=False)
    outside_builder.recover(h.workspace.resolve(), h.artifacts, h.request(), "opencode")
    assert not os.path.lexists(h.workspace / ".git")


class _FailingSink:
    calls: list[ModelCallRecord]
    attempt = 1
    reason = None

    def __init__(self) -> None:
        self.calls = []
        self.fail = True

    def budget(self) -> str | None:
        return None

    def book(self, call: ModelCallRecord) -> None:
        if self.fail:
            raise RuntimeError("meter down")
        self.calls.append(call)


def test_a_failed_booking_then_a_restart_keeps_the_repository(tmp_path: Path) -> None:
    fake = stand_in(tmp_path / "bin", [oc_success()])
    sink = _FailingSink()
    h = Harness(settings_for(tmp_path, fake.program), sink=sink)  # type: ignore[arg-type]
    head = _repo(h.workspace)
    with pytest.raises(MeterError):
        OutsideBuilder("opencode", fake.program.resolve(), h.settings).build(h.request())
    assert _git(h.workspace, "rev-parse", "HEAD") == head
    sink.fail = False
    result = OutsideBuilder("opencode", fake.program.resolve(), h.settings).build(h.request())
    assert result["status"] == "done"
    assert _git(h.workspace, "rev-parse", "HEAD") == head


def test_holding_that_fails_after_the_progress_file_keeps_the_repository(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    fake = stand_in(tmp_path / "bin", [oc_success()])
    h = Harness(settings_for(tmp_path, fake.program))
    head = _repo(h.workspace)
    real_rename = os.rename

    def rename(src: Any, dst: Any, *a: Any, **kw: Any) -> None:
        if str(src).endswith("/.git"):
            raise OSError(errno.EXDEV, "cross-device link")
        real_rename(src, dst, *a, **kw)

    monkeypatch.setattr(os, "rename", rename)
    with pytest.raises(OutsideStopError):
        OutsideBuilder("opencode", fake.program.resolve(), h.settings).build(h.request())
    monkeypatch.setattr(os, "rename", real_rename)
    assert _git(h.workspace, "rev-parse", "HEAD") == head
    # whatever was left, the next attempt's recover keeps the repository
    outside_builder.recover(h.workspace.resolve(), h.artifacts, h.request(), "opencode")
    assert _git(h.workspace, "rev-parse", "HEAD") == head
    assert fake.count == 0


def test_a_git_held_found_at_the_hold_is_never_swapped_in(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    fake = stand_in(tmp_path / "bin", [oc_success()])
    h = Harness(settings_for(tmp_path, fake.program))
    head = _repo(h.workspace)
    stale = h.artifacts / outside_builder.HELD
    stale.mkdir(parents=True)
    (stale / "stale").write_text("not this run's")
    monkeypatch.setattr(outside_builder, "recover", lambda *a: None)  # pyright: ignore[reportUnknownLambdaType]
    with pytest.raises(OutsideStopError):
        OutsideBuilder("opencode", fake.program.resolve(), h.settings).build(h.request())
    assert _git(h.workspace, "rev-parse", "HEAD") == head
    assert (stale / "stale").exists()
    assert fake.count == 0
