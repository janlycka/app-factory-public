"""Close-out S2: an emulator left by a dead engine is cleaned by the next `emulator-run` of
any run, not only by the same run. Once the machine-wide lock is held (so no live session
can own them), every `<artifacts_dir>/*/emulator-current.json` is recovered as ADR-017
section 4.5 says: its group killed only when a member carries its mark, the file removed.
Without the lock nothing is touched."""

import fcntl
import json
import os
import subprocess
import sys
from pathlib import Path
from typing import Any

import pytest

from apk_fake import TEST_PKG, fake_apk
from app_factory import flutter_checks, flutter_device, flutter_env
from flutter_fakes import Machine, make_machine


def _run(m: Machine) -> dict[str, Any]:
    (m.ws / "build/app/outputs/flutter-apk").mkdir(parents=True, exist_ok=True)
    (m.ws / "build/app/outputs/flutter-apk/app-debug.apk").write_bytes(fake_apk(TEST_PKG))
    return flutter_device.emulator_run(
        m.ws, m.settings, m.artifacts, m.settings.data_dir, 0, 120.0, package="dev.appfactory.atest"
    )


def _leftover(m: Machine, run_id: str, mark: str) -> tuple[subprocess.Popen[bytes], Path]:
    env = {"PATH": "/usr/bin:/bin", flutter_device.MARK_VAR: mark}
    proc = subprocess.Popen(
        [sys.executable, "-c", "import time; time.sleep(600)"], env=env, start_new_session=True
    )
    folder = m.settings.artifacts_dir / run_id
    folder.mkdir(parents=True, exist_ok=True)
    path = folder / flutter_device.PROGRESS
    path.write_text(json.dumps({"mark": mark, "pid": proc.pid, "pgid": proc.pid}))
    return proc, path


def test_a_leftover_of_another_run_is_recovered_once_the_lock_is_held(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    m = make_machine(tmp_path, monkeypatch)
    proc, path = _leftover(m, "r-20261206-dead00", "feedfacecafe0001")
    try:
        result = _run(m)
        assert result["passed"] is True, result
        assert proc.wait(timeout=10) is not None  # killed
        assert not path.exists()
    finally:
        if proc.poll() is None:
            proc.kill()
            proc.wait()


def test_without_the_lock_no_leftover_is_touched(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    m = make_machine(tmp_path, monkeypatch)
    monkeypatch.setitem(flutter_checks.TIMEOUTS, "emulator_lock", 0.3)
    proc, path = _leftover(m, "r-20261206-live00", "feedfacecafe0002")
    lock = flutter_env.lock_path(m.settings)
    lock.parent.mkdir(parents=True, exist_ok=True)
    fd = os.open(lock, os.O_RDWR | os.O_CREAT, 0o600)
    try:
        fcntl.flock(fd, fcntl.LOCK_EX)  # another engine's live session
        result = _run(m)
        assert result["detail"] == "emulator busy"
        assert proc.poll() is None
        assert path.exists()
    finally:
        os.close(fd)
        proc.kill()
        proc.wait()
