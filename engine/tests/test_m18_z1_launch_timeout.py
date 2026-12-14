"""A slow cold start is not "did not start" (fix, run `r-20261211-bec15a`).

On a loaded machine `am start -W` gives up waiting after about 10 s and prints `Status:
timeout` with exit 0, while the app goes on starting. Reproduced on the factory's
emulator with that run's APK: `Status: timeout`, `LaunchState: UNKNOWN (-1)`, `WaitTime:
12683`; the same APK, less loaded, gave `Status: ok` with `TotalTime: 11305`. The check
read only `Status: ok`, so all three rounds of that run failed `emulator-run` with "did
not start". Now a timeout goes on to the first frame and the process check, which
decide; an error from `am start` still fails at once."""

from pathlib import Path
from typing import Any

import pytest

from apk_fake import TEST_PKG, fake_apk
from app_factory import flutter_device
from flutter_fakes import FLAT, GOOD, Machine, make_machine

TIMED_OUT = (
    "Starting: Intent { cmp=dev.appfactory.factory_app/.MainActivity }\n"
    "Status: timeout\n"
    "LaunchState: UNKNOWN (-1)\n"
    "Activity: dev.appfactory.factory_app/.MainActivity\n"
    "WaitTime: 12683\n"
    "Complete"
)


def _run(m: Machine) -> dict[str, Any]:
    (m.ws / "build/app/outputs/flutter-apk").mkdir(parents=True, exist_ok=True)
    (m.ws / "build/app/outputs/flutter-apk/app-debug.apk").write_bytes(fake_apk(TEST_PKG))
    return flutter_device.emulator_run(
        m.ws, m.settings, m.artifacts, m.settings.data_dir, 0, 120.0, package="dev.appfactory.atest"
    )


def _shots(m: Machine) -> int:
    return sum(1 for c in m.adb_calls() if c[2:] == ["exec-out", "screencap", "-p"])


def test_a_launch_wait_that_timed_out_still_passes_on_its_first_frame(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    m = make_machine(tmp_path, monkeypatch)
    m.set_adb({"am_start": TIMED_OUT, "screens": m.screens(FLAT, GOOD, GOOD)})
    result = _run(m)
    assert result["passed"] is True, result
    assert result["detail"] == ""
    assert (m.settings.data_dir / result["screenshot"]).read_bytes() == GOOD


def test_after_a_timeout_a_dead_app_is_crashed_and_a_blank_one_blank(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    m = make_machine(tmp_path, monkeypatch)
    m.set_adb({"am_start": TIMED_OUT, "screens": m.screens(GOOD, GOOD), "pidof": ""})
    assert _run(m)["detail"] == "crashed"
    m = make_machine(tmp_path / "blank", monkeypatch)
    m.set_adb({"am_start": TIMED_OUT, "screens": m.screens(FLAT)})
    assert _run(m)["detail"] == "blank screen"


def test_error_dialogs_are_hidden_before_the_install(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The same load made System UI miss its start-up at boot (`system_app_anr` in rounds 1
    and 2); its "isn't responding" dialog then covered the app, and was what the first
    frame kept. With `hide_error_dialogs` set, Android shows no such dialog (it stops the
    app instead), so the screenshot is the app's or the check fails."""
    m = make_machine(tmp_path, monkeypatch)
    m.set_adb({"screens": m.screens(GOOD, GOOD)})
    assert _run(m)["passed"] is True
    device = [c[2:] for c in m.adb_calls() if c[:2] == ["-s", flutter_device.SERIAL]]
    hide = ["shell", "settings", "put", "global", "hide_error_dialogs", "1"]
    assert hide in device
    assert device.index(hide) < next(i for i, c in enumerate(device) if c[:1] == ["install"])


@pytest.mark.parametrize(
    "out",
    [
        "Starting: Intent { cmp=dev.appfactory.factory_app/.MainActivity }\n"
        "Error type 3\n"
        "Error: Activity class {dev.appfactory.factory_app/"
        "dev.appfactory.factory_app.MainActivity} does not exist.",
        "Starting: Intent { cmp=dev.appfactory.factory_app/.MainActivity }\n"
        "Error: Activity not started, unable to resolve Intent\n"
        "Status: timeout",
        "",
    ],
)
def test_an_error_or_no_status_still_did_not_start(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, out: str
) -> None:
    m = make_machine(tmp_path, monkeypatch)
    m.set_adb({"am_start": out, "screens": m.screens(GOOD, GOOD)})
    result = _run(m)
    assert result["passed"] is False
    assert result["detail"] == "did not start"
    assert _shots(m) == 0
