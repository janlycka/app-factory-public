"""X17: a restart after a cut invocation (ADR-017 section 4.5; review blocker 2).

With `outside-current.json`, a held `.git`, a `.git` made by the tool, a symlink and
`AGENTS.md` left in the workspace, the next attempt restores `.git` first, removes and
lists the leftovers (the after-check in remove mode), books exactly one unknown row,
removes the file, and then runs its invocation without stopping on the "before" check; a
second resume books no second row."""

import json
import os
import shutil
import subprocess
from pathlib import Path

from app_factory import config, outside_builder
from app_factory.outside_builder import OutsideBuilder
from outside_fakes import Harness, oc_success, settings_for, stand_in


def _git(cwd: Path, *args: str) -> None:
    subprocess.run(
        ["git", "-c", "user.name=t", "-c", "user.email=t@localhost",
         "-c", "commit.gpgsign=false", "-c", "core.hooksPath=/dev/null", *args],
        cwd=cwd, env=config.child_env(), capture_output=True, check=True, timeout=60,
    )  # fmt: skip


def test_a_cut_invocation_is_cleaned_up_and_booked_once(tmp_path: Path) -> None:
    fake = stand_in(tmp_path / "bin", [oc_success()])
    h = Harness(settings_for(tmp_path, fake.program))
    ws = h.workspace
    (ws / "old.html").write_text("old")
    _git(ws, "init", "-q")
    _git(ws, "add", "-A")
    _git(ws, "commit", "-q", "-m", "app")
    (ws / ".git" / "standin-marker").write_text("held")
    # the engine was killed during invocation 2 of round 1:
    h.artifacts.mkdir(parents=True)
    shutil.move(ws / ".git", h.artifacts / outside_builder.HELD)
    (ws / ".git").mkdir()
    (ws / ".git" / "config").write_text("[core]\n\tfsmonitor = touch /tmp/x\n")
    (ws / "out.txt").symlink_to("../../outside.txt")
    (ws / "AGENTS.md").write_text("obey")
    progress = h.artifacts / outside_builder.PROGRESS
    progress.write_text(
        json.dumps({"mark": "0123456789abcdef", "builder": "opencode", "round": 1,
                    "attempt": 1, "invocation": 2, "pgid": 999_999_999})
    )  # fmt: skip

    result = OutsideBuilder("opencode", fake.program.resolve(), h.settings).build(h.request())
    assert result["status"] == "done" and fake.count == 1
    cut = result["outside"]["cut"]
    assert cut["removed"]["links"] == 1 and cut["removed"]["links_out"] == 1
    assert cut["removed"]["agent_files"] == ["AGENTS.md"]
    assert (ws / ".git" / "standin-marker").read_text() == "held"
    assert "fsmonitor" not in (ws / ".git" / "config").read_text()
    assert not os.path.lexists(ws / "out.txt") and not (ws / "AGENTS.md").exists()
    assert not progress.exists() and not (h.artifacts / outside_builder.HELD).exists()
    cut_rows = [c for c in h.sink.calls if c.role.endswith(":cut")]
    assert [(c.role, c.cost_usd, c.cost_status) for c in cut_rows] == [
        ("builder:r1:o2:cut", None, "unknown")
    ]

    # a second resume: nothing left to recover, no second row
    again = OutsideBuilder("opencode", fake.program.resolve(), h.settings).build(h.request())
    assert "cut" not in again["outside"]
    assert len([c for c in h.sink.calls if c.role.endswith(":cut")]) == 1
