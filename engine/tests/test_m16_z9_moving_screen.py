"""Close-out S8: an animated first screen is not a blank screen (ADR-019 section 8.3, G3).
When no two consecutive screenshots are identical within the cap, and the last three or
more were all non-flat, the last one is kept and `emulator-run` passes with the
information detail `moving screen: last shot kept`. `blank screen` only when no
screenshot was non-flat; non-flat shots that do not end in three in a row fail with
`screen did not settle`."""

from pathlib import Path
from typing import Any

import pytest

from apk_fake import TEST_PKG, fake_apk
from app_factory import flutter_checks, flutter_device
from flutter_fakes import FLAT, GOOD, OTHER, PALE, Machine, make_machine


def _run(m: Machine) -> dict[str, Any]:
    (m.ws / "build/app/outputs/flutter-apk").mkdir(parents=True, exist_ok=True)
    (m.ws / "build/app/outputs/flutter-apk/app-debug.apk").write_bytes(fake_apk(TEST_PKG))
    return flutter_device.emulator_run(
        m.ws, m.settings, m.artifacts, m.settings.data_dir, 1, 120.0, package="dev.appfactory.atest"
    )


def _shots(m: Machine) -> int:
    return sum(1 for c in m.adb_calls() if c[2:] == ["exec-out", "screencap", "-p"])


def test_an_animated_screen_passes_with_the_last_shot_kept(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    m = make_machine(tmp_path, monkeypatch)
    m.set_adb({"screens": m.screens(*([GOOD, OTHER] * 40))})
    result = _run(m)
    assert result["passed"] is True, result
    assert result["detail"] == "moving screen: last shot kept"
    shot = (m.settings.data_dir / result["screenshot"]).read_bytes()
    n = _shots(m)
    assert n == flutter_device.SHOT_TRIES  # the cap
    assert shot == [GOOD, OTHER][(n - 1) % 2]


def test_the_cap_by_time_also_keeps_a_moving_screen(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    m = make_machine(tmp_path, monkeypatch)
    # 5 s, not 2: under load (a gate beside an emulator) 2 s fitted fewer than three shots
    monkeypatch.setitem(flutter_checks.TIMEOUTS, "start", 5.0)
    m.set_adb({"screens": m.screens(FLAT, FLAT, *([PALE, GOOD, OTHER] * 40))})
    result = _run(m)
    assert result["passed"] is True, result
    assert result["detail"] == "moving screen: last shot kept"


@pytest.mark.parametrize(
    "images,detail",
    [
        ([FLAT], "blank screen"),
        ([GOOD, FLAT] * 40, "screen did not settle"),
        ([FLAT] * 27 + [GOOD, OTHER] + [FLAT], "screen did not settle"),
    ],
)
def test_otherwise_it_fails(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, images: list[bytes], detail: str
) -> None:
    m = make_machine(tmp_path, monkeypatch)
    m.set_adb({"screens": m.screens(*images)})
    result = _run(m)
    assert result["passed"] is False
    assert result["detail"] == detail
    assert result["screenshot"] is None
    assert not list(m.artifacts.glob("screenshot-*"))
