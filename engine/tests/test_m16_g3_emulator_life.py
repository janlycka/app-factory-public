"""G3: the emulator's life (ADR-019 sections 8.1, 8.3, 8.4). `adb` and the emulator get
exactly the allow-listed environment; the start argv is exact; the progress file holds the
mark before the start; boot waits for `sys.boot_completed`; then airplane mode, uninstall,
install and `am start -W` in that order; the first frame is two consecutive identical,
non-flat screenshots and the second is kept; flat images fail with `blank screen` (an
animated screen: `test_m16_z9_moving_screen.py`), no process with `crashed`, and bytes
that are not a PNG are not kept; the group is always killed after `emu kill`; after
success, failure and timeout the emulator and a child that left its group are gone, `adb
kill-server` ran, the progress file is gone and the lock is free; a live session is
stopped at exit; a leftover progress file whose group carries no mark is not signalled."""

import fcntl
import json
import os
import signal
import subprocess
import sys
import time
from pathlib import Path
from typing import Any

import pytest

from apk_fake import TEST_PKG, fake_apk
from app_factory import flutter_checks, flutter_device, flutter_env
from flutter_fakes import FLAT, GOOD, OTHER, PALE, Machine, make_machine

ENV_NAMES = {
    "HOME",
    "ANDROID_ADB_SERVER_PORT",
    "ADB_USB",
    "ADB_MDNS",
    "ANDROID_AVD_HOME",
    "ANDROID_HOME",
    "PATH",
    "LANG",
    "FACTORY_EMULATOR_MARK",
}


def _run(m: Machine, seconds: float = 120.0) -> dict[str, Any]:
    (m.ws / "build/app/outputs/flutter-apk").mkdir(parents=True, exist_ok=True)
    (m.ws / "build/app/outputs/flutter-apk/app-debug.apk").write_bytes(fake_apk(TEST_PKG))
    return flutter_device.emulator_run(
        m.ws,
        m.settings,
        m.artifacts,
        m.settings.data_dir,
        3,
        seconds,
        package="dev.appfactory.atest",
    )


def _gone(pid: int) -> bool:
    try:
        stat = Path(f"/proc/{pid}/stat").read_text()
    except OSError:
        return True
    return stat[stat.rfind(")") + 2] == "Z"


def _cleaned_up(m: Machine) -> None:
    emu = m.emulator_state()
    assert emu, "the emulator was started"
    end = time.monotonic() + 5
    while time.monotonic() < end and not (_gone(emu["pid"]) and _gone(emu["child"])):
        time.sleep(0.05)
    assert _gone(emu["pid"]) and _gone(emu["child"])
    calls = m.adb_calls()
    kill = calls.index(["-s", "emulator-5584", "emu", "kill"])
    assert calls[kill + 1 :] == [["kill-server"]]
    assert m.adb_entries()[-1]["env"]["ANDROID_ADB_SERVER_PORT"] == "5137"
    assert not (m.artifacts / "emulator-current.json").exists()
    fd = os.open(flutter_env.lock_path(m.settings), os.O_RDWR)
    try:
        fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)  # free
    finally:
        os.close(fd)


def test_the_environment_and_the_start_argv_are_exact(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    for name in ("OPENROUTER_API_KEY", "ANTHROPIC_API_KEY", "FACTORY_API_TOKEN", "GITHUB_TOKEN"):
        monkeypatch.setenv(name, "secret-value")
    m = make_machine(tmp_path, monkeypatch)
    result = _run(m)
    assert result["passed"] is True, result
    entries = m.adb_entries() + m.emulator_calls()
    marks = {e["env"]["FACTORY_EMULATOR_MARK"] for e in entries}
    assert len(marks) == 1
    for e in entries:
        assert set(e["env_names"]) == ENV_NAMES, e["argv"]
        env = e["env"]
        assert env["HOME"] == str(m.fh / "adb-home")
        assert (env["ANDROID_ADB_SERVER_PORT"], env["ADB_USB"], env["ADB_MDNS"]) == (
            "5137",
            "0",
            "0",
        )
        assert env["ANDROID_AVD_HOME"] == str(tmp_path / "avd")
        assert env["ANDROID_HOME"] == str(m.android)
        assert (env["PATH"], env["LANG"]) == ("/usr/bin:/bin", "C.UTF-8")
    start = m.emulator_calls()
    assert len(start) == 1
    assert start[0]["argv"] == [
        "-avd",
        "factory-test",
        "-port",
        "5584",
        "-no-window",
        "-no-audio",
        "-no-snapshot-save",
        "-no-boot-anim",
        "-gpu",
        "swiftshader_indirect",
        "-feature",
        "-Vulkan",
    ]
    assert start[0]["progress"]["mark"] == marks.pop()  # written before the start
    _cleaned_up(m)


def test_boot_waits_then_airplane_uninstall_install_start_in_order(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    m = make_machine(tmp_path, monkeypatch)
    m.set_adb({"boot_after": 3, "screens": m.screens(GOOD, GOOD)})
    result = _run(m)
    assert result["passed"] is True, result
    device = [c[2:] for c in m.adb_calls() if c[:1] == ["-s"]]
    boots = [n for n, c in enumerate(device) if c == ["shell", "getprop", "sys.boot_completed"]]
    assert len(boots) == 4
    order = [
        next(n for n, c in enumerate(device) if c[: len(p)] == p)
        for p in (
            ["shell", "cmd", "connectivity", "airplane-mode", "enable"],
            ["uninstall"],
            ["install", "-r"],
            [
                "shell",
                "am",
                "start",
                "-W",
                "-n",
                "dev.appfactory.atest/dev.appfactory.factory_app.MainActivity",
            ],
        )
    ]
    assert boots[-1] < order[0] < order[1] < order[2] < order[3]
    install = device[order[2]]
    assert install[-1] == str((m.ws / "build/app/outputs/flutter-apk/app-debug.apk").resolve())
    assert result["emulator"]["boot_seconds"] is not None


def test_the_first_frame_is_two_identical_non_flat_screenshots(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    m = make_machine(tmp_path, monkeypatch)
    m.set_adb({"screens": m.screens(FLAT, PALE, GOOD, GOOD, OTHER)})
    result = _run(m)
    assert result["passed"] is True, result
    shot = m.settings.data_dir / result["screenshot"]
    assert shot.name == "screenshot-r3.png"
    assert shot.read_bytes() == GOOD
    assert (
        flutter_device.flat(FLAT)
        and not flutter_device.flat(PALE)
        and not flutter_device.flat(GOOD)
    )
    _cleaned_up(m)


@pytest.mark.parametrize("screens", ["only flat", "not a png"])
def test_no_stable_frame_is_a_blank_screen(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, screens: str
) -> None:
    # non-flat images that never repeat now pass (close-out S8, test_m16_z9_moving_screen)
    m = make_machine(tmp_path, monkeypatch)
    monkeypatch.setitem(flutter_checks.TIMEOUTS, "start", 2.0)
    images = {
        "only flat": [FLAT],
        "not a png": [b"\xff\xd8\xff\xe0JFIF" + b"x" * 64],
    }[screens]
    m.set_adb({"screens": m.screens(*images)})
    result = _run(m)
    assert result["passed"] is False and result["detail"] == "blank screen"
    assert result["screenshot"] is None
    assert not list(m.artifacts.glob("screenshot-*"))
    _cleaned_up(m)


def test_no_process_after_start_is_crashed(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    m = make_machine(tmp_path, monkeypatch)
    m.set_adb({"pidof": "", "screens": m.screens(GOOD, GOOD)})
    result = _run(m)
    assert result["passed"] is False and result["detail"] == "crashed"
    _cleaned_up(m)


def test_the_group_is_killed_also_when_emu_kill_exits_0(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    m = make_machine(tmp_path, monkeypatch)  # the fake's `emu kill` exits 0 and leaves the emulator
    killed: list[int] = []
    real = os.killpg

    def spy(pgid: int, sig: int) -> None:
        killed.append(pgid)
        real(pgid, sig)

    monkeypatch.setattr(flutter_device.os, "killpg", spy)
    result = _run(m)
    assert result["passed"] is True
    assert m.emulator_state()["pgid"] in killed
    _cleaned_up(m)


def test_a_boot_that_never_completes_is_stopped_and_cleaned_up(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    m = make_machine(tmp_path, monkeypatch)
    monkeypatch.setitem(flutter_checks.TIMEOUTS, "emulator_boot", 1.0)
    m.set_adb({"boot_after": 10**6, "screens": m.screens(GOOD)})
    result = _run(m)
    assert result["passed"] is False and result["detail"] == "emulator did not start"
    _cleaned_up(m)


def test_the_runs_time_running_out_is_a_timeout(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    m = make_machine(tmp_path, monkeypatch)
    m.set_adb({"boot_after": 10**6, "screens": m.screens(GOOD)})
    result = _run(m, seconds=1.5)
    assert result["passed"] is False and result["detail"] == "timeout"
    _cleaned_up(m)


ATEXIT = r"""
import dataclasses, sys, time
from pathlib import Path
from app_factory import flutter_device
from app_factory.config import Settings
data, android, artifacts = sys.argv[1:4]
flutter_device.KILL_WAIT = 0.5
settings = dataclasses.replace(Settings.for_data_dir(Path(data)), android_home=android)
env = flutter_device.device_env(settings, "mark-atexit")
s = flutter_device.Session(settings=settings, env=env, mark="mark-atexit",
                           artifacts=Path(artifacts), deadline=time.monotonic() + 60)
flutter_device._start(s)
for _ in range(200):
    if Path(sys.argv[4]).exists():
        break
    time.sleep(0.02)
"""


def test_a_live_session_is_stopped_at_exit(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    m = make_machine(tmp_path, monkeypatch)
    m.artifacts.mkdir(parents=True, exist_ok=True)
    done = subprocess.run(
        [
            sys.executable,
            "-c",
            ATEXIT,
            str(m.settings.data_dir),
            str(m.android),
            str(m.artifacts),
            str(m.state / "emulator.json"),
        ],
        capture_output=True,
        timeout=60,
    )
    assert done.returncode == 0, done.stderr[-400:]
    emu = m.emulator_state()
    end = time.monotonic() + 5
    while time.monotonic() < end and not (_gone(emu["pid"]) and _gone(emu["child"])):
        time.sleep(0.05)
    assert _gone(emu["pid"]) and _gone(emu["child"])
    assert ["-s", "emulator-5584", "emu", "kill"] in m.adb_calls()
    assert not (m.artifacts / "emulator-current.json").exists()


def _sleeper(env: dict[str, str]) -> subprocess.Popen[bytes]:
    return subprocess.Popen(
        [sys.executable, "-c", "import time; time.sleep(60)"], env=env, start_new_session=True
    )


def test_a_leftover_progress_file_is_signalled_only_with_the_mark(tmp_path: Path) -> None:
    artifacts = tmp_path / "artifacts"
    artifacts.mkdir()
    progress = artifacts / "emulator-current.json"
    plain = _sleeper({"PATH": "/usr/bin:/bin"})
    marked = _sleeper({"PATH": "/usr/bin:/bin", "FACTORY_EMULATOR_MARK": "left-over"})
    try:
        progress.write_text(
            json.dumps({"mark": "left-over-a", "pid": plain.pid, "pgid": plain.pid})
        )
        assert flutter_device.recover(artifacts) is False
        time.sleep(0.2)
        assert plain.poll() is None  # not signalled: its group carries no mark
        assert not progress.exists()
        progress.write_text(
            json.dumps({"mark": "left-over", "pid": marked.pid, "pgid": marked.pid})
        )
        assert flutter_device.recover(artifacts) is True
        assert marked.wait(timeout=5) == -signal.SIGKILL
    finally:
        for p in (plain, marked):
            p.kill()
            p.wait()
