"""Close-out N5: a failed `pub get --offline` in the red-first skeleton is its own reason,
not "the criteria tests do not compile": `LiveFlutterKit.red_first` gives `pub get
failed` for every criterion and runs no test, and the tests stage stops the run with
`red first: pub get --offline failed`, never retried."""

from pathlib import Path
from typing import Any

import pytest

from app_factory import flutter_target
from app_factory.flutter_checks import LiveFlutterKit
from app_factory.plugs import ScriptedFlutterKit
from flutter_fakes import CRITS, IDS, make_machine
from test_m16_w4_red_first import _run


def test_the_live_kit_reports_pub_get_failed_and_runs_no_test(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    m = make_machine(tmp_path, monkeypatch, tool={"pub get --offline": {"rc": 69}})
    red = m.artifacts / "red-first"
    kit = LiveFlutterKit(m.settings)
    kit.prepare(red, m.settings)
    flutter_target.write_file(red, flutter_target.CRITERIA_TEST, flutter_target.generate(CRITS))
    got = kit.red_first(red, CRITS, m.settings, 600.0)
    assert got == dict.fromkeys(IDS, "pub get failed")
    assert "test:criteria" not in m.commands()


class _NoPackages(ScriptedFlutterKit):
    def red_first(
        self, folder: Path, criteria: list[dict[str, Any]], settings: Any, seconds_left: float
    ) -> dict[str, str]:
        super().red_first(folder, criteria, settings, seconds_left)
        return {str(c["id"]): flutter_target.RED_PUB_GET for c in criteria}


def test_the_run_stops_with_its_own_reason(tmp_path: Path) -> None:
    engine, run_id, (view, fake) = _run(tmp_path, _NoPackages())
    try:
        assert view.summary.status == "stopped"
        assert view.summary.stop_reason == "red first: pub get --offline failed"
        rows = [s for s in engine.record.stages(run_id) if s.stage == "criteria_tests"]
        assert [s.outcome for s in rows] == ["failed"]
        assert fake.count == 0
    finally:
        engine.close()
