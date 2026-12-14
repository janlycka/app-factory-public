"""X18: a stale process group is not killed (ADR-017 section 4.5; review blocker 3).

The progress file written before `Popen` already holds the mark; a recorded `pgid` whose
members carry no such mark (a live process of this test, standing for one after a reboot)
is not signalled and survives; one whose member carries the mark is killed."""

import json
import os
import subprocess
import sys
import time
from pathlib import Path
from typing import Any

import pytest

from app_factory import outside_builder
from app_factory.outside_builder import OutsideBuilder
from outside_fakes import Harness, alive, kill_all, oc_success, settings_for, stand_in

SLEEP = [sys.executable, "-c", "import time; time.sleep(600)"]


class _Kill(BaseException):
    """Stands in for the engine being killed."""


def test_the_progress_file_holds_the_mark_before_the_program_starts(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    fake = stand_in(tmp_path / "bin", [oc_success()])
    h = Harness(settings_for(tmp_path, fake.program))
    real = subprocess.Popen
    seen: list[dict[str, Any]] = []

    def popen(cmd: list[str], *args: Any, **kw: Any) -> Any:
        if "--version" not in cmd:
            seen.append(json.loads((h.artifacts / outside_builder.PROGRESS).read_text()))
            raise _Kill()
        return real(cmd, *args, **kw)

    monkeypatch.setattr(outside_builder.subprocess, "Popen", popen)
    with pytest.raises(_Kill):
        OutsideBuilder("opencode", fake.program.resolve(), h.settings).build(h.request())
    monkeypatch.undo()
    (written,) = seen
    assert len(written["mark"]) == 16 and "pgid" not in written
    assert (written["builder"], written["round"], written["invocation"]) == ("opencode", 0, 1)


def _start(env: dict[str, str] | None = None) -> subprocess.Popen[bytes]:
    return subprocess.Popen(SLEEP, start_new_session=True, env=env)


def test_a_group_without_the_mark_survives_and_one_with_it_is_killed(tmp_path: Path) -> None:
    fake = stand_in(tmp_path / "bin", [oc_success()])
    h = Harness(settings_for(tmp_path, fake.program))
    mark = "fedcba9876543210"
    stranger = _start()
    ours = _start({**os.environ, outside_builder.MARK_VAR: mark})
    try:
        time.sleep(0.2)
        assert not outside_builder.group_is_ours(stranger.pid, mark)
        assert outside_builder.group_is_ours(ours.pid, mark)

        h.artifacts.mkdir(parents=True)
        progress = h.artifacts / outside_builder.PROGRESS
        progress.write_text(json.dumps({"mark": mark, "round": 0, "invocation": 1,
                                        "pgid": stranger.pid}))  # fmt: skip
        outside_builder.recover(h.workspace, h.artifacts, h.request(), "opencode")
        time.sleep(0.2)
        assert alive(stranger.pid), "a group that carries no mark was signalled"

        progress.write_text(json.dumps({"mark": mark, "round": 0, "invocation": 1,
                                        "pgid": ours.pid}))  # fmt: skip
        outside_builder.recover(h.workspace, h.artifacts, h.request(), "opencode")
        ours.wait(timeout=10)
        assert not alive(ours.pid)
        assert alive(stranger.pid)
    finally:
        kill_all([stranger.pid, ours.pid])
        for p in (stranger, ours):
            p.wait(timeout=10)
