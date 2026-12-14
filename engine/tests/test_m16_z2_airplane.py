"""Close-out S1: airplane mode's result is not ignored (ADR-019 section 8.3). The enable
must exit 0 and `settings get global airplane_mode_on` must then print `1`; otherwise
`emulator-run` fails with `airplane mode not on`, nothing is installed or started, and the
emulator is stopped."""

from pathlib import Path
from typing import Any

import pytest

from apk_fake import TEST_PKG, fake_apk
from app_factory import flutter_device
from flutter_fakes import GOOD, Machine, make_machine


def _run(m: Machine) -> dict[str, Any]:
    (m.ws / "build/app/outputs/flutter-apk").mkdir(parents=True, exist_ok=True)
    (m.ws / "build/app/outputs/flutter-apk/app-debug.apk").write_bytes(fake_apk(TEST_PKG))
    return flutter_device.emulator_run(
        m.ws, m.settings, m.artifacts, m.settings.data_dir, 0, 120.0, package="dev.appfactory.atest"
    )


def _device(m: Machine) -> list[list[str]]:
    return [c[2:] for c in m.adb_calls() if c[:1] == ["-s"]]


def test_airplane_mode_is_read_back_before_the_install(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    m = make_machine(tmp_path, monkeypatch)
    result = _run(m)
    assert result["passed"] is True, result
    device = _device(m)
    enable = device.index(["shell", "cmd", "connectivity", "airplane-mode", "enable"])
    read = device.index(["shell", "settings", "get", "global", "airplane_mode_on"])
    install = next(n for n, c in enumerate(device) if c[:1] == ["install"])
    assert enable < read < install


@pytest.mark.parametrize("plan", [{"airplane_rc": 1}, {"airplane_on": "0"}, {"airplane_on": ""}])
def test_airplane_mode_not_on_fails_and_installs_nothing(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, plan: dict[str, Any]
) -> None:
    m = make_machine(tmp_path, monkeypatch)
    m.set_adb({"screens": m.screens(GOOD, GOOD), **plan})
    result = _run(m)
    assert result["passed"] is False
    assert result["detail"] == "airplane mode not on"
    assert result["screenshot"] is None
    device = _device(m)
    assert not any(c[:1] in (["install"], ["uninstall"]) for c in device)
    assert not any(c[:3] == ["shell", "am", "start"] for c in device)
    assert ["emu", "kill"] in device  # stopped all the same
    assert not (m.artifacts / flutter_device.PROGRESS).exists()
