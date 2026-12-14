"""K7: probe and full run (ADR-019 sections 7.1, 7.2). The probe runs pub get, analyze and
both test runs only; a full run adds the build and the emulator; `pub get` with network
runs on every check run, and `pub get --offline` before each analyze, test and build; a
failed `pub-get` skips all others and a failed build skips `emulator-run`; each item has
`seconds`; a command past its timeout (or past the run's time left) is killed with its
group and fails with `timeout`; no raw output line reaches the state, the record, the
events or `GET /runs/{id}/trace`."""

import dataclasses
import json
import os
import time
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient

from app_factory import api, check_names, flutter_checks, flutter_env, graph
from app_factory.flutter_checks import LiveFlutterKit
from flutter_fakes import IDS, item, make_machine
from outside_fakes import PHONE_IDEA, oc_phone_success, phone_approve, phone_engine, stand_in

PROBE_ITEMS = ["pub-get", "flutter-analyze", *[f"criterion:{c}" for c in IDS], "flutter-test"]
FILES = {"test/widget_test.dart": "void main() {}\n"}


def _gone(pid: int) -> bool:
    try:
        stat = Path(f"/proc/{pid}/stat").read_text()
    except OSError:
        return True
    return stat[stat.rfind(")") + 2] == "Z"


def _wait_gone(pid: int, seconds: float = 5.0) -> bool:
    end = time.monotonic() + seconds
    while time.monotonic() < end:
        if _gone(pid):
            return True
        time.sleep(0.05)
    return False


def _with_tests(m: Any) -> None:
    from app_factory import flutter_target

    for rel, text in FILES.items():
        flutter_target.write_file(m.ws, rel, text)


def test_the_probe_runs_pub_get_analyze_and_both_test_runs_only(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    m = make_machine(tmp_path, monkeypatch, tool={"test:criteria": {"pass": "all"}})
    _with_tests(m)
    result = LiveFlutterKit(m.settings).check(m.request(only=check_names.PROBE))
    assert [i["name"] for i in result["items"]] == PROBE_ITEMS
    assert m.commands() == [
        "pub get --offline",  # pub-get: offline first (close-out S7)
        "pub get --offline",
        "analyze",
        "pub get --offline",
        "test:criteria",
        "pub get --offline",
        "test:builder",
    ]
    assert m.adb_calls() == [] and m.emulator_calls() == []
    assert result["passed"] is True and result["screenshot"] is None
    assert all(isinstance(i["seconds"], float) for i in result["items"])


def test_a_full_run_adds_the_build_and_the_emulator(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    m = make_machine(tmp_path, monkeypatch, tool={"test:criteria": {"pass": "all"}})
    _with_tests(m)
    kit = LiveFlutterKit(m.settings)
    result = kit.check(m.request(only=None, round=2))
    assert [i["name"] for i in result["items"]] == [
        *PROBE_ITEMS,
        "flutter-build-debug",
        "emulator-run",
    ]
    assert m.commands()[-2:] == ["pub get --offline", "build"]
    assert result["passed"] is True, result["items"]
    assert result["screenshot"] == f"artifacts/{m.ws.name}/screenshot-r2.png"
    assert result["review_image"] == result["screenshot"]
    assert (m.settings.data_dir / result["screenshot"]).is_file()
    assert result["emulator"]["serial"] == "emulator-5584"
    assert all(isinstance(i["seconds"], float) for i in result["items"])
    # pub-get runs again on the next check run: no "unchanged" skip
    before = len(m.commands())
    kit.check(m.request())
    assert m.commands()[before] == "pub get --offline"


def test_a_failed_pub_get_skips_all_others(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    m = make_machine(
        tmp_path, monkeypatch, tool={"pub get --offline": {"rc": 69}, "pub get": {"rc": 65}}
    )
    result = LiveFlutterKit(m.settings).check(m.request(only=None))
    assert item(result, "pub-get")["detail"] == "failed"
    assert [i["detail"] for i in result["items"][1:]] == ["skipped"] * (len(result["items"]) - 1)
    assert m.commands() == ["pub get --offline", "pub get"]


def test_a_failed_build_skips_the_emulator(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    m = make_machine(tmp_path, monkeypatch, tool={"build": {"rc": 1, "apk": "none"}})
    result = LiveFlutterKit(m.settings).check(m.request(only=None))
    assert item(result, "emulator-run")["detail"] == "skipped"
    assert m.emulator_calls() == []


def test_a_command_past_its_timeout_is_killed_with_its_group(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    m = make_machine(tmp_path, monkeypatch, tool={"analyze": {"sleep": 60, "spawn": True}})
    monkeypatch.setitem(flutter_checks.TIMEOUTS, "analyze", 1.0)
    started = time.monotonic()
    result = LiveFlutterKit(m.settings).check(m.request())
    assert time.monotonic() - started < 30
    assert item(result, "flutter-analyze")["detail"] == "timeout"
    call = next(c for c in m.tool_calls() if c["key"] == "analyze")
    assert _wait_gone(call["pid"]) and _wait_gone(call["child"])


def test_a_command_past_the_runs_time_left_is_killed(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    m = make_machine(
        tmp_path, monkeypatch, tool={"pub get --offline": {"sleep": 60, "spawn": True}}
    )
    started = time.monotonic()
    result = LiveFlutterKit(m.settings).check(m.request(seconds_left=1.5))
    assert time.monotonic() - started < 30
    assert item(result, "pub-get")["detail"] == "timeout"
    call = m.tool_calls()[0]
    assert _wait_gone(call["pid"]) and _wait_gone(call["child"])


MARKER = "RAWLINE-K7-5e1d"


def test_no_raw_output_reaches_the_state_the_record_the_events_or_the_trace(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    noisy = {"stdout": f"{MARKER} out\n", "stderr": f"{MARKER} err\n"}
    tool = {
        "create": {"stderr": f"{MARKER} create\n"},
        "pub get": dict(noisy),
        "pub get --offline": dict(noisy),
        "analyze": {"stdout": f"{MARKER} analyzing\n", "stderr": f"{MARKER}\n"},
        "test:criteria": {"pass": "all", "marker": MARKER, "raw_lines": [MARKER], "stderr": MARKER},
        "build": dict(noisy),
    }
    m = make_machine(tmp_path, monkeypatch, tool=tool)
    fake = stand_in(tmp_path / "oc", [oc_phone_success()])
    settings = dataclasses.replace(
        m.settings, opencode_bin=str(fake.program), claude_code_bin=str(fake.program)
    )
    engine = phone_engine(settings, kit=LiveFlutterKit())
    try:
        run_id = engine.start(PHONE_IDEA)
        view = engine.answer(run_id, "spec", phone_approve(), "t")
        assert view.waiting_for == "result", view.summary.stop_reason
        assert m.commands().count("pub get --offline") >= 2  # the probe and the checks
        assert "build" in m.commands()
        assert MARKER in (m.sdk / flutter_env.DART).read_text()  # the fake prints it
        values = engine.state(run_id).values
        assert MARKER not in json.dumps(values, default=str)
        events = engine.record.events_after(0, run_id)
        assert MARKER not in json.dumps(
            [dataclasses.asdict(e) if dataclasses.is_dataclass(e) else str(e) for e in events],
            default=str,
        )
        client = TestClient(
            api.create_app(engine, engine.record, "k7-token", graph.graph_description())
        )
        resp = client.get(f"/runs/{run_id}/trace", headers={"Authorization": "Bearer k7-token"})
        assert resp.status_code == 200
        assert MARKER not in resp.text
    finally:
        engine.close()
    skip = {Path(settings.flutter_home).resolve(), settings.workspaces_dir.resolve()}
    for here, dirs, names in os.walk(settings.data_dir):
        dirs[:] = [d for d in dirs if (Path(here) / d).resolve() not in skip]
        for n in names:
            data = (Path(here) / n).read_bytes()
            assert MARKER.encode() not in data, Path(here) / n
