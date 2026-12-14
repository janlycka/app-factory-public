"""M11 review fix 2: whatever raises during an invocation, `.git` comes back, the progress
file goes and the invocation is booked; the after-check's removal survives a folder made
read-only and counts what it could not remove (shown in `unseen`)."""

import os
import subprocess
from pathlib import Path
from typing import Any

import pytest

from app_factory import config, outside_builder
from app_factory.outside_builder import OutsideBuilder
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
    (ws / ".git" / "standin-marker").write_text("held")
    return _git(ws, "rev-parse", "HEAD")


def test_an_after_check_that_raises_still_restores_git_and_books(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    fake = stand_in(tmp_path / "bin", [oc_success()])
    h = Harness(settings_for(tmp_path, fake.program))
    head = _repo(h.workspace)
    real = outside_builder.check_workspace

    def check(ws: Path, phase: Any) -> dict[str, Any]:
        if phase == "after":
            raise PermissionError("read-only")
        return real(ws, phase)

    monkeypatch.setattr(outside_builder, "check_workspace", check)
    with pytest.raises(PermissionError):
        OutsideBuilder("opencode", fake.program.resolve(), h.settings).build(h.request())
    assert (h.workspace / ".git" / "standin-marker").read_text() == "held"
    assert _git(h.workspace, "rev-parse", "HEAD") == head
    assert not (h.artifacts / outside_builder.HELD).exists()
    assert not (h.artifacts / outside_builder.PROGRESS).exists()
    assert [c.role for c in h.sink.calls] == ["builder:r0:o1:s1"]

    monkeypatch.setattr(outside_builder, "check_workspace", real)
    result = OutsideBuilder("opencode", fake.program.resolve(), h.settings).build(h.request())
    assert result["status"] == "done"
    assert _git(h.workspace, "rev-parse", "HEAD") == head


def test_a_dot_file_in_a_read_only_folder_is_removed(tmp_path: Path) -> None:
    plan = [[["write", "sub/.hidden", "x"], ["write", "sub/b.html", "b"],
             ["chmod", "sub", 0o500], *oc_success()]]  # fmt: skip
    fake = stand_in(tmp_path / "bin", plan)
    h = Harness(settings_for(tmp_path, fake.program))
    result = OutsideBuilder("opencode", fake.program.resolve(), h.settings).build(h.request())
    removed = result["outside"]["invocations"][0]["removed"]
    assert removed["dot_entries"] == ["sub/.hidden"]
    assert removed["stuck"] == 0
    assert not os.path.lexists(h.workspace / "sub" / ".hidden")
    assert result["status"] == "done"
    assert result["outside"]["unseen"] == list(outside_builder.UNSEEN["opencode"])


def test_what_cannot_be_removed_is_counted_and_shown(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    fake = stand_in(tmp_path / "bin", [[["write", ".hidden", "x"], *oc_success()]])
    h = Harness(settings_for(tmp_path, fake.program))
    real_unlink = os.unlink

    def unlink(path: Any, *a: Any, **kw: Any) -> None:
        if str(path).endswith(".hidden"):
            raise PermissionError("no")
        real_unlink(path, *a, **kw)

    monkeypatch.setattr(os, "unlink", unlink)
    result = OutsideBuilder("opencode", fake.program.resolve(), h.settings).build(h.request())
    monkeypatch.setattr(os, "unlink", real_unlink)
    assert result["outside"]["invocations"][0]["removed"]["stuck"] == 1
    assert any("could not be removed" in line for line in result["outside"]["unseen"])
