"""Close-out N7: `prepare` (the skeleton's `flutter create`) is capped by the run's time
left, and for a workspace its scratch copies go under `<artifacts>/<run_id>/`, not the
artifacts root. The tests stage passes both for the workspace and the red-first skeleton."""

import time
from pathlib import Path
from typing import Any

import pytest

from app_factory import flutter_env
from app_factory.errors import FlutterStopError
from app_factory.flutter_checks import LiveFlutterKit
from app_factory.plugs import ScriptedFlutterKit
from flutter_fakes import make_machine
from test_m16_w4_red_first import _run


def test_create_is_capped_by_the_time_left_and_copies_go_under_the_run(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    m = make_machine(tmp_path, monkeypatch, tool={"create": {"sleep": 60}})
    seen: list[dict[str, Any]] = []
    real = flutter_env.execute

    def spy(*a: Any, **kw: Any) -> flutter_env.Result:
        seen.append(kw)
        return real(*a, **kw)

    monkeypatch.setattr(flutter_env, "execute", spy)
    fresh = m.settings.workspaces_dir / "r-20261207-fresh0"
    started = time.monotonic()
    with pytest.raises(FlutterStopError):
        LiveFlutterKit(m.settings).prepare(
            fresh, m.settings, artifacts=m.artifacts, seconds_left=0.5
        )
    assert time.monotonic() - started < 20
    assert seen[0]["timeout"] == 0.5
    assert seen[0]["scratch_root"] == m.artifacts


class _Seen(ScriptedFlutterKit):
    def __init__(self) -> None:
        super().__init__()
        self.prepared: list[dict[str, Any]] = []

    def prepare(
        self,
        folder: Path,
        settings: Any,
        *,
        artifacts: Path | None = None,
        seconds_left: float | None = None,
    ) -> None:
        self.prepared.append({"artifacts": artifacts, "seconds_left": seconds_left})
        super().prepare(folder, settings, artifacts=artifacts, seconds_left=seconds_left)


def test_the_tests_stage_passes_the_runs_folder_and_time_left(tmp_path: Path) -> None:
    kit = _Seen()
    engine, run_id, _ = _run(tmp_path, kit)
    try:
        assert len(kit.prepared) == 2  # the workspace and the red-first skeleton
        for p in kit.prepared:
            assert p["artifacts"] == engine.settings.artifacts_dir / run_id
            assert p["seconds_left"] is not None and 0 < p["seconds_left"] < float("inf")
    finally:
        engine.close()
