"""I1: the seam between tasks 1 to 4 (ADR-019 section 19; LessonsLearned M6a). One
scripted run through the API with the real `LiveFlutterKit`, the fake executables of
`flutter_fakes.py` and a stand-in outside builder, from the spec approval to the result
approval: the tests stage generates the file and runs red first through the real `prepare`
and probe, the builder's probe and the checks stage use the same kit, and the screenshot
path in the payload is served by the API route (tested by its public behaviour: status,
type, bytes). A second run: a restore made during the checks reaches
`nodes.protected_changes`, and the run's second one stops it with `tests:changed`."""

import dataclasses
import time
from pathlib import Path
from typing import Any, cast

import pytest
from fastapi.testclient import TestClient

from app_factory import api, check_names, flutter_target, graph, nodes
from app_factory.flutter_checks import LiveFlutterKit
from app_factory.runner import Engine
from app_factory.state import RunState
from flutter_fakes import GOOD, Machine, make_machine
from outside_fakes import (
    PHONE_IDEA,
    oc_phone_success,
    phone_approve,
    phone_engine,
    stand_in,
)

TOKEN = "i1-test-token-0123456789abcdef"
AUTH = {"Authorization": f"Bearer {TOKEN}"}


def _engine(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, tool: dict[str, Any]
) -> tuple[Engine, Machine, Any]:
    m = make_machine(tmp_path / "m", monkeypatch, tool=tool)
    fake = stand_in(tmp_path / "bin", [oc_phone_success()])
    settings = dataclasses.replace(m.settings, opencode_bin=str(fake.program))
    return phone_engine(settings, kit=LiveFlutterKit(settings)), m, fake


def _client(engine: Engine) -> TestClient:
    app = api.create_app(engine, engine.record, TOKEN, graph.graph_description(), poll_seconds=0.05)
    return TestClient(app)


def _wait(client: TestClient, run_id: str, kind: str) -> dict[str, Any]:
    deadline = time.monotonic() + 60
    while True:
        view = client.get(f"/runs/{run_id}", headers=AUTH).json()
        status = view["summary"]["status"]
        if status in ("stopped", "failed", "done"):
            return view
        if view["waiting_for"] == kind and status == "waiting":
            return view
        assert time.monotonic() < deadline, view["summary"]
        time.sleep(0.05)


def _start(client: TestClient) -> str:
    run_id = client.post("/runs", headers=AUTH, json={"idea": PHONE_IDEA}).json()["run_id"]
    view = _wait(client, run_id, "spec")
    assert view["pending"]["target"] == flutter_target.TARGET
    resp = client.post(
        f"/runs/{run_id}/answer", headers=AUTH, json={"kind": "spec", "answer": phone_approve()}
    )
    assert resp.status_code in (200, 202), resp.text
    return run_id


def test_a_phone_run_through_the_api_reaches_the_result_and_serves_its_screenshot(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    engine, m, fake = _engine(tmp_path, monkeypatch, {"test:criteria": {"pass": "all"}})
    try:
        with _client(engine) as client:
            run_id = _start(client)
            view = _wait(client, run_id, "result")
            assert view["waiting_for"] == "result", view["summary"]
            values = engine.state(run_id).values
            ws = Path(values["workspace"]).resolve()
            red = (engine.settings.artifacts_dir / run_id / "red-first").resolve()

            # the tests stage: the generated file, red first through the real prepare
            tests = values["criteria_tests"]
            assert (ws / flutter_target.CRITERIA_TEST).read_text() == tests["text"]
            assert tests["text"] == flutter_target.generate(values["plan"]["criteria"])
            calls = m.tool_calls()
            where = [(c["key"], Path(c["cwd"]).resolve()) for c in calls]
            assert ("create", red) in where and ("test:criteria", red) in where
            assert ("create", ws) in where  # the first run's skeleton in the workspace
            # the builder's probe and the checks stage ran on the same kit, in the workspace
            crit_runs = [k for k, cwd in where if k == "test:criteria" and cwd == ws]
            assert len(crit_runs) >= 2
            assert ("build", ws) in where
            build = values["builds"][-1]
            assert build["status"] == "done" and build["protected_restored"] == 0
            assert fake.count == 1

            # the payload's screenshot, served by the route
            checks = view["pending"]["checks"]
            assert checks["passed"] is True
            shot = checks["screenshot"]
            assert shot == f"artifacts/{run_id}/screenshot-r0.png"
            assert (engine.settings.data_dir / shot).read_bytes() == GOOD
            resp = client.get(f"/runs/{run_id}/screenshot?round=0", headers=AUTH)
            assert resp.status_code == 200
            assert resp.headers["content-type"] == "image/png"
            assert resp.content == GOOD
            assert client.get(f"/runs/{run_id}/screenshot?round=1", headers=AUTH).status_code == 404
            assert client.get(f"/runs/{run_id}/screenshot?round=0").status_code == 401
    finally:
        engine.close()


def test_a_restore_during_the_checks_reaches_the_run_wide_count(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The build command rewrites the criteria file every time: the kit restores it and
    fails every criterion with `tests changed`; that is the run's first change. The fix
    round's checks restore it again: the second change stops the run in `checks`."""
    rewrite = {"ops": [["write", flutter_target.CRITERIA_TEST, "void main() {}\n"]]}
    tool = {"test:criteria": {"pass": "all"}, "build": rewrite}
    engine, _m, _fake = _engine(tmp_path, monkeypatch, tool)
    try:
        with _client(engine) as client:
            run_id = _start(client)
            view = _wait(client, run_id, "result")
            assert view["summary"]["status"] == "stopped", view["summary"]
            assert view["summary"]["stop_reason"] == nodes.TESTS_CHANGED_TWICE
            values = engine.state(run_id).values
            first = values["checks"][0]
            assert first["protected_restored"] == [flutter_target.CRITERIA_TEST]
            details = {i["name"]: i["detail"] for i in first["items"] if not i["passed"]}
            crits = [n for n in details if n.startswith("criterion:")]
            assert crits and all(details[n] == "tests changed" for n in crits)
            assert nodes.protected_changes(cast(RunState, values)) >= 1
            stops = [
                e.data
                for e in engine.record.events_after(0, run_id, 5000)
                if e.type == "guard_stop"
            ]
            assert [s["kind"] for s in stops] == [nodes.TESTS_CHANGED]
            ws = Path(values["workspace"])
            assert (ws / flutter_target.CRITERIA_TEST).read_text() == values["criteria_tests"][
                "text"
            ]
            assert check_names.PROBE == "criteria"
    finally:
        engine.close()
