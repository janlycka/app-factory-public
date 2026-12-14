"""G1: the emulator guard (ADR-019 section 8.2) runs right after boot, before any
device-changing command, and again before install and start. Install and start happen
only when the serial is the one the session started and matches `emulator-<n>`,
`ro.kernel.qemu` or `ro.boot.qemu` is `1`, and `emu avd name` is `factory-test`; a fake
phone, an emulator with both properties `0` and an emulator of another AVD are refused with
`not an emulator`, and no airplane mode, uninstall, install or `am start` is sent. Target
of `off_rule1_emulator_only`: every test here goes red with it."""

import time
from pathlib import Path
from typing import Any

import pytest

from apk_fake import TEST_PKG, fake_apk
from app_factory import flutter_device
from flutter_fakes import GOOD, Machine, make_machine

CHANGING = (
    ["shell", "cmd", "connectivity", "airplane-mode", "enable"],
    ["uninstall", "dev.appfactory.atest"],
    ["install", "-r"],
    ["shell", "am", "start"],
)


def _run(m: Machine) -> dict[str, Any]:
    (m.ws / "build/app/outputs/flutter-apk").mkdir(parents=True, exist_ok=True)
    (m.ws / "build/app/outputs/flutter-apk/app-debug.apk").write_bytes(fake_apk(TEST_PKG))
    return flutter_device.emulator_run(
        m.ws, m.settings, m.artifacts, m.settings.data_dir, 0, 120.0, package="dev.appfactory.atest"
    )


def _device(argv: list[str]) -> list[str]:
    return argv[2:] if len(argv) > 2 and argv[0] == "-s" else []


def _changing(argv: list[str]) -> bool:
    rest = _device(argv)
    return any(rest[: len(c)] == c for c in CHANGING)


def _guards_before(calls: list[list[str]], index: int) -> int:
    """How many complete guards (a qemu property read and `emu avd name`) ran after boot and
    before `calls[index]`, since the previous device-changing command."""
    start = 0
    for n in range(index - 1, -1, -1):
        if _changing(calls[n]):
            start = n + 1
            break
    window = [_device(c) for c in calls[start:index]]
    prop = any(
        w[:2] == ["shell", "getprop"] and w[2] in ("ro.kernel.qemu", "ro.boot.qemu") for w in window
    )
    name = ["emu", "avd", "name"] in window
    return int(prop and name)


def test_the_guard_runs_after_boot_and_before_install_and_start(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    m = make_machine(tmp_path, monkeypatch)
    result = _run(m)
    assert result["passed"] is True, result
    calls = m.adb_calls()
    changing = [n for n, c in enumerate(calls) if _changing(c)]
    assert [_device(calls[n])[:2] for n in changing] == [
        ["shell", "cmd"],
        ["uninstall", "dev.appfactory.atest"],
        ["install", "-r"],
        ["shell", "am"],
    ]
    boot = max(
        n for n, c in enumerate(calls) if _device(c) == ["shell", "getprop", "sys.boot_completed"]
    )
    assert boot < changing[0]
    airplane, _uninstall, install, start = changing
    assert _guards_before(calls, airplane) == 1
    assert _guards_before(calls, install) == 1
    assert _guards_before(calls, start) == 1
    assert result["emulator"]["qemu_prop"] == "ro.kernel.qemu"


def _refused(m: Machine) -> None:
    result = _run(m)
    assert result["passed"] is False
    assert result["detail"] == "not an emulator"
    assert not [c for c in m.adb_calls() if _changing(c)]
    assert result["screenshot"] is None


def test_a_fake_phone_is_refused(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    m = make_machine(
        tmp_path, monkeypatch, adb={"props": {"ro.kernel.qemu": "", "ro.boot.qemu": ""}}
    )
    monkeypatch.setattr(flutter_device, "SERIAL", "R5CT1234")
    _refused(m)
    assert all(c[2] == "R5CT1234" for c in m.adb_calls() if c[1:2] == ["-s"])


def test_an_emulator_with_both_props_0_is_refused(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    m = make_machine(
        tmp_path, monkeypatch, adb={"props": {"ro.kernel.qemu": "0", "ro.boot.qemu": "0"}}
    )
    _refused(m)


def test_an_emulator_of_another_avd_is_refused(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    m = make_machine(tmp_path, monkeypatch, adb={"avd_name": "someone-elses-avd"})
    _refused(m)


def test_ro_boot_qemu_alone_is_enough(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    m = make_machine(tmp_path, monkeypatch)
    m.set_adb(
        {"props": {"ro.kernel.qemu": "", "ro.boot.qemu": "1"}, "screens": m.screens(GOOD, GOOD)}
    )
    result = _run(m)
    assert result["passed"] is True
    assert result["emulator"]["qemu_prop"] == "ro.boot.qemu"


def test_a_serial_other_than_the_one_started_is_refused(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    m = make_machine(tmp_path, monkeypatch)
    s = flutter_device.Session(
        settings=m.settings,
        env=flutter_device.device_env(m.settings, "mark-g1"),
        mark="mark-g1",
        artifacts=m.artifacts,
        deadline=time.monotonic() + 30,
        started="emulator-5584",
        serial="emulator-5586",
    )
    with pytest.raises(flutter_device.NotAnEmulatorError):
        flutter_device.require_emulator(s)
    s.serial = "emulator-5584"
    flutter_device.require_emulator(s)  # the same device, as started: passes
    s.started = s.serial = "R5CT1234"
    with pytest.raises(flutter_device.NotAnEmulatorError):
        flutter_device.require_emulator(s)
