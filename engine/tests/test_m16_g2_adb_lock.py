"""G2: every `adb` argv to a device carries `-s <serial>` (ADR-019 sections 8.1, 8.2):
`adb_argv` refuses an empty serial; a phone also listed in `adb devices` gets no command;
`emulator-5584` already listed fails with `emulator port in use` and starts nothing; with
`emulator.lock` held elsewhere, `emulator-run` waits, then fails with `emulator busy` when
the wait (or the run's time) runs out, and goes ahead when the lock is released in time."""

import fcntl
import os
import threading
import time
from pathlib import Path
from typing import Any

import pytest

from apk_fake import TEST_PKG, fake_apk
from app_factory import flutter_checks, flutter_device, flutter_env
from flutter_fakes import GOOD, Machine, make_machine


def _run(m: Machine, seconds: float = 120.0) -> dict[str, Any]:
    (m.ws / "build/app/outputs/flutter-apk").mkdir(parents=True, exist_ok=True)
    (m.ws / "build/app/outputs/flutter-apk/app-debug.apk").write_bytes(fake_apk(TEST_PKG))
    return flutter_device.emulator_run(
        m.ws,
        m.settings,
        m.artifacts,
        m.settings.data_dir,
        0,
        seconds,
        package="dev.appfactory.atest",
    )


def test_adb_argv_refuses_an_empty_serial() -> None:
    adb = Path("/x/adb")
    with pytest.raises(ValueError):
        flutter_device.adb_argv("", "shell", "pidof", "x", adb=adb)
    assert flutter_device.adb_argv("emulator-5584", "install", "-r", "a.apk", adb=adb) == [
        "/x/adb",
        "-s",
        "emulator-5584",
        "install",
        "-r",
        "a.apk",
    ]
    with pytest.raises(ValueError):
        flutter_device.server_argv("shell", "ls", adb=adb)


def test_a_listed_phone_gets_no_command(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    m = make_machine(tmp_path, monkeypatch)
    m.set_adb({"devices": ["R5CT1234"], "screens": m.screens(GOOD, GOOD)})
    result = _run(m)
    assert result["passed"] is True, result
    calls = m.adb_calls()
    assert calls
    for argv in calls:
        assert "R5CT1234" not in argv
        assert argv in (["devices"], ["kill-server"]) or argv[:2] == ["-s", "emulator-5584"], argv


def test_the_port_in_use_fails_and_starts_nothing(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    m = make_machine(tmp_path, monkeypatch, adb={"devices": ["emulator-5584"]})
    result = _run(m)
    assert result["passed"] is False and result["detail"] == "emulator port in use"
    assert m.emulator_calls() == []
    assert [c for c in m.adb_calls() if c[:1] == ["-s"]] == []


def _hold(m: Machine) -> int:
    path = flutter_env.lock_path(m.settings)
    path.parent.mkdir(parents=True, exist_ok=True)
    fd = os.open(path, os.O_RDWR | os.O_CREAT)
    fcntl.flock(fd, fcntl.LOCK_EX)
    return fd


def test_a_held_lock_runs_out_on_the_runs_time(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    m = make_machine(tmp_path, monkeypatch)
    fd = _hold(m)
    try:
        started = time.monotonic()
        result = _run(m, seconds=1.0)
        waited = time.monotonic() - started
    finally:
        os.close(fd)
    assert result["detail"] == "emulator busy"
    assert 0.8 <= waited < 10
    assert m.adb_calls() == [] and m.emulator_calls() == []


def test_a_held_lock_runs_out_on_the_lock_timeout(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    m = make_machine(tmp_path, monkeypatch)
    monkeypatch.setitem(flutter_checks.TIMEOUTS, "emulator_lock", 1.0)
    fd = _hold(m)
    try:
        result = _run(m, seconds=600.0)
    finally:
        os.close(fd)
    assert result["detail"] == "emulator busy"
    assert m.emulator_calls() == []


def test_a_lock_released_in_time_goes_ahead(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    m = make_machine(tmp_path, monkeypatch)
    fd = _hold(m)
    timer = threading.Timer(0.6, os.close, args=(fd,))
    timer.start()
    try:
        result = _run(m, seconds=60.0)
    finally:
        timer.join()
    assert result["passed"] is True, result
    assert len(m.emulator_calls()) == 1
