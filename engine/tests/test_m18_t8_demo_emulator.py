"""T8 (ADR-021 section 1): the demo emulator. It starts without `-no-window`, and its
environment adds exactly `DISPLAY`, `WAYLAND_DISPLAY`, `XDG_RUNTIME_DIR` and `XAUTHORITY`
to the check's. Airplane mode is turned off. The demo is not in `_SESSIONS` and survives
`stop_all`. A second install restarts it. A taken emulator lock gives "emulator busy" at
once. A check stage's `recover_all` stops a running demo by its mark, then the check runs
as before."""

import contextlib
import fcntl
import json
import logging
import os
import signal
import subprocess
import sys
import time
from collections.abc import Iterator
from pathlib import Path

import pytest

from apk_fake import TEST_PKG, fake_apk
from app_factory import flutter_device, flutter_env
from app_factory.flutter_checks import LiveFlutterKit
from flutter_fakes import GOOD, Machine, make_machine

CHECK_ENV = {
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
DISPLAY = {
    "DISPLAY": ":0",
    "WAYLAND_DISPLAY": "wayland-0",
    "XDG_RUNTIME_DIR": "/run/user/1000",
    "XAUTHORITY": "/home/x/.Xauthority",
}


def _alive(pid: int) -> bool:
    try:
        stat = Path(f"/proc/{pid}/stat").read_text()
    except OSError:
        return False
    return stat[stat.rfind(")") + 2] != "Z"


def _gone(pid: int, seconds: float = 5.0) -> bool:
    end = time.monotonic() + seconds
    while time.monotonic() < end:
        if not _alive(pid):
            return True
        time.sleep(0.05)
    return False


DEMO_RUN = "r-20261208-dddddd"
"""Review nit: the demo lies under another run's artifacts folder than the check's, so
only `recover_all` (every run's folder) can find it."""


def _demo_dir(m: Machine) -> Path:
    return m.settings.artifacts_dir / DEMO_RUN


@pytest.fixture
def m(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Iterator[Machine]:
    for k, v in DISPLAY.items():
        monkeypatch.setenv(k, v)
    monkeypatch.setenv("OPENROUTER_API_KEY", "secret-value")
    machine = make_machine(tmp_path, monkeypatch)
    yield machine
    flutter_device.recover_all(machine.settings)
    for state in (machine.emulator_state(),):
        for key in ("pid", "child"):
            if state.get(key):
                with contextlib.suppress(OSError):
                    os.kill(state[key], signal.SIGKILL)


def _apk(m: Machine) -> Path:
    path = _demo_dir(m) / "apk-x86_64.apk"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(fake_apk(TEST_PKG))
    return path


def _demo(m: Machine) -> str:
    apk = _apk(m)
    return flutter_device.demo_install(m.settings, apk.parent, apk, package="dev.appfactory.atest")


def test_t8_the_demo_starts_with_a_window_and_airplane_mode_off(m: Machine) -> None:
    apk = _apk(m)
    assert (
        flutter_device.demo_install(m.settings, apk.parent, apk, package="dev.appfactory.atest")
        == "ok"
    )
    (start,) = m.emulator_calls()
    assert "-no-window" not in start["argv"]
    assert start["argv"][:4] == ["-avd", "factory-test", "-port", "5584"]
    assert start["argv"][4:] == [f for f in flutter_device.START_FLAGS if f != "-no-window"]
    entries = m.adb_entries() + m.emulator_calls()
    for e in entries:
        assert set(e["env_names"]) == CHECK_ENV | set(DISPLAY), e["argv"]
    progress = json.loads((_demo_dir(m) / flutter_device.PROGRESS).read_text())
    assert progress["mark"] == start["env"]["FACTORY_EMULATOR_MARK"]
    assert progress["pid"] == m.emulator_state()["pid"]
    device = [c[2:] for c in m.adb_calls() if c[:2] == ["-s", "emulator-5584"]]
    off = ["shell", "cmd", "connectivity", "airplane-mode", "disable"]
    assert off in device
    assert ["shell", "cmd", "connectivity", "airplane-mode", "enable"] not in device
    install = device.index(["install", "-r", str(apk)])
    assert device.index(off) < install
    assert any(c[:2] == ["shell", "monkey"] for c in device[install + 1 :])
    # the lock is free again, the emulator still runs
    fd = os.open(flutter_env.lock_path(m.settings), os.O_RDWR)
    try:
        fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
    finally:
        os.close(fd)
    assert _alive(m.emulator_state()["pid"])
    assert (_demo_dir(m) / flutter_device.PROGRESS).exists()
    assert not (m.artifacts / flutter_device.PROGRESS).exists()


def test_t8_only_the_display_variables_that_are_set_are_added(
    m: Machine, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.delenv("WAYLAND_DISPLAY")
    env = flutter_device.demo_env(m.settings, "abc")
    assert set(env) == CHECK_ENV | (set(DISPLAY) - {"WAYLAND_DISPLAY"})
    assert {k: env[k] for k in ("DISPLAY", "XAUTHORITY")} == {
        "DISPLAY": ":0",
        "XAUTHORITY": "/home/x/.Xauthority",
    }
    assert env.items() >= flutter_device.device_env(m.settings, "abc").items()


def test_t8_the_demo_is_not_a_session_and_survives_stop_all(m: Machine) -> None:
    assert _demo(m) == "ok"
    assert flutter_device._SESSIONS == {}
    pid = m.emulator_state()["pid"]
    flutter_device.stop_all()
    time.sleep(0.2)
    assert _alive(pid)


def test_t8_a_second_install_restarts_it(m: Machine) -> None:
    assert _demo(m) == "ok"
    first = m.emulator_state()
    assert _demo(m) == "ok"
    second = m.emulator_state()
    assert second["pid"] != first["pid"]
    assert _gone(first["pid"]) and _gone(first["child"])
    assert _alive(second["pid"])
    assert len(m.emulator_calls()) == 2


def test_t8_a_taken_lock_gives_emulator_busy_at_once(m: Machine) -> None:
    path = flutter_env.lock_path(m.settings)
    path.parent.mkdir(parents=True, exist_ok=True)
    fd = os.open(path, os.O_RDWR | os.O_CREAT)
    fcntl.flock(fd, fcntl.LOCK_EX)
    try:
        started = time.monotonic()
        assert _demo(m) == "emulator busy"
        assert time.monotonic() - started < 2.0
    finally:
        os.close(fd)
    assert m.emulator_calls() == []
    assert [c for c in m.adb_calls() if c[:1] == ["-s"]] == []


def test_t8_a_check_stops_the_demo_by_its_mark_then_runs(m: Machine) -> None:
    """The demo lies under another run's folder; the check's `recover_all` finds it by its
    mark. A process named by a stale progress file but without the mark survives."""
    assert _demo(m) == "ok"
    demo = m.emulator_state()
    stranger = subprocess.Popen(
        [sys.executable, "-c", "import time; time.sleep(600)"], start_new_session=True
    )
    try:
        stale = m.settings.artifacts_dir / "r-20261208-eeeeee"
        stale.mkdir(parents=True)
        (stale / flutter_device.PROGRESS).write_text(
            json.dumps({"mark": "0123456789abcdef", "pid": stranger.pid, "pgid": stranger.pid})
        )
        m.set_adb({"screens": m.screens(GOOD, GOOD)})
        (m.ws / "build/app/outputs/flutter-apk").mkdir(parents=True, exist_ok=True)
        (m.ws / "build/app/outputs/flutter-apk/app-debug.apk").write_bytes(fake_apk(TEST_PKG))
        result = flutter_device.emulator_run(
            m.ws,
            m.settings,
            m.artifacts,
            m.settings.data_dir,
            0,
            120,
            package="dev.appfactory.atest",
        )
        assert result["passed"] is True, result
        assert _gone(demo["pid"]) and _gone(demo["child"])
        assert _alive(stranger.pid)  # unmarked: never signalled
        check = m.emulator_calls()[-1]
        assert "-no-window" in check["argv"]
        assert check["argv"] != m.emulator_calls()[0]["argv"]
        assert not (_demo_dir(m) / flutter_device.PROGRESS).exists()
        assert not (_demo_dir(m) / flutter_device.PROGRESS).exists()
    finally:
        stranger.kill()
        stranger.wait()


def test_t8_the_demo_outlives_the_engine_that_started_it(m: Machine) -> None:
    """A real child process stands in for the engine: it starts the demo and exits; the
    (fake) emulator lives on until the next `recover_all`."""
    apk = _apk(m)
    code = (
        "import dataclasses, sys\n"
        "from pathlib import Path\n"
        "from app_factory import flutter_device\n"
        "from app_factory.config import Settings\n"
        "s = Settings.for_data_dir(Path(sys.argv[1]), env_file=Path(sys.argv[2]))\n"
        "s = dataclasses.replace(s, android_home=sys.argv[3], flutter_home=sys.argv[4])\n"
        "print(flutter_device.demo_install(\n"
        "    s, Path(sys.argv[5]), Path(sys.argv[6]), package='dev.appfactory.atest'\n"
        "))\n"
    )
    s = m.settings
    done = subprocess.run(
        [
            sys.executable,
            "-c",
            code,
            str(s.data_dir),
            str(m.tmp / ".env"),
            str(s.android_home),
            str(s.flutter_home),
            str(apk.parent),
            str(apk),
        ],
        capture_output=True,
        text=True,
        timeout=120,
        check=False,
    )
    assert done.returncode == 0, done.stderr[-2000:]
    assert done.stdout.strip() == "ok"
    demo = m.emulator_state()
    time.sleep(0.3)
    assert _alive(demo["pid"]) and _alive(demo["child"])
    assert (_demo_dir(m) / flutter_device.PROGRESS).exists()
    flutter_device.recover_all(m.settings)
    assert _gone(demo["pid"]) and _gone(demo["child"])


def test_t8_airplane_mode_that_stays_on_is_logged_not_fatal(
    m: Machine, caplog: pytest.LogCaptureFixture
) -> None:
    m.set_adb({"airplane_off_rc": 1})
    with caplog.at_level(logging.WARNING, logger="app_factory.flutter_device"):
        assert _demo(m) == "ok"
    assert flutter_device.AIRPLANE_OFF_FAILED in caplog.messages


def test_t8_the_checks_recover_their_own_folder_under_the_lock(
    m: Machine, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Review nit: `flutter_checks.check` called `recover` without the emulator lock."""
    held: list[bool] = []
    real = flutter_device.recover

    def spy(artifacts: Path) -> bool:
        fd = os.open(flutter_env.lock_path(m.settings), os.O_RDWR | os.O_CREAT)
        try:
            fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
            held.append(False)
        except BlockingIOError:
            held.append(True)
        finally:
            os.close(fd)
        return real(artifacts)

    monkeypatch.setattr(flutter_device, "recover", spy)
    m.set_tool({"test:criteria": {"pass": "all"}})
    m.set_adb({"screens": m.screens(GOOD, GOOD)})
    LiveFlutterKit(m.settings).check(m.request(only=None))
    assert held and held[0] is True
    # a lock held elsewhere (a demo starting): the check does not wait long, nor recover
    held.clear()
    fd = os.open(flutter_env.lock_path(m.settings), os.O_RDWR | os.O_CREAT)
    fcntl.flock(fd, fcntl.LOCK_EX)
    monkeypatch.setattr(flutter_device, "RECOVER_LOCK_SECONDS", 0.2)
    try:
        assert flutter_device.recover_locked(m.settings, m.artifacts) is False
    finally:
        os.close(fd)
    assert held == []


def test_t8_a_demo_that_fails_is_stopped(m: Machine) -> None:
    m.set_adb({"props": {"ro.kernel.qemu": "0", "ro.boot.qemu": "0"}})
    assert _demo(m) == "not an emulator"
    assert _gone(m.emulator_state()["pid"])
    assert [c[2:] for c in m.adb_calls() if c[:1] == ["-s"] and "install" in c] == []
    assert not (_demo_dir(m) / flutter_device.PROGRESS).exists()


def test_t8_an_app_signed_with_an_older_key_is_replaced_on_the_factory_emulator(
    m: Machine,
) -> None:
    """T8 (M18 live check, 9 December): the factory's emulator held a factory app signed
    with an earlier setup's debug key, and adb printed INSTALL_FAILED_UPDATE_INCOMPATIBLE
    on stderr, which the demo never read ("install failed"). The factory's own emulator is
    its test device: the old app is uninstalled and the install tried once more."""
    m.set_adb({"older_key": True})
    assert _demo(m) == "ok"
    calls = [c[2:] for c in m.adb_calls() if c[:1] == ["-s"]]
    installs = [c for c in calls if c[:1] == ["install"]]
    assert len(installs) == 2
    assert ["uninstall", "dev.appfactory.atest"] in calls


def test_t8_an_older_key_that_stays_gives_its_reason(m: Machine) -> None:
    """T8: when the old app cannot be uninstalled, the reason names the key, not a bare
    "install failed"."""
    m.set_adb({"older_key": True, "uninstall_rc": 1})
    assert _demo(m) == flutter_device.SIGNED_OLDER
