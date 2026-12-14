"""T3 (ADR-021 section 1): `POST /runs/{id}/install` refuses, before any `adb` or Flutter
command: a serial not in the last listing; a run neither waiting at the result approval
nor delivered; a target other than `flutter-android`; a delivered app whose folder's
`HEAD` is not the delivered commit or whose tree is dirty; a phone install without the
ready item "arm64 warmed"."""

import subprocess
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app_factory import api, devices, graph
from app_factory.runner import Engine, auto_approve
from devices_fakes import SERIAL, UserAdb, arm64_ready, phone_run, user_adb
from flutter_fakes import Machine, make_machine
from outside_fakes import PHONE_IDEA, phone_engine

TOKEN = "t" * 40
AUTH = {"Authorization": f"Bearer {TOKEN}"}


def _client(engine: Engine) -> TestClient:
    return TestClient(api.create_app(engine, engine.record, TOKEN, graph.graph_description()))


def _refused(
    client: TestClient, run_id: str, device: str, reason: str, fake: UserAdb, m: Machine
) -> None:
    resp = client.post(f"/runs/{run_id}/install", headers=AUTH, json={"device": device})
    assert resp.status_code == 409, resp.text
    assert resp.json()["detail"]["error"] == reason
    assert fake.installs() == []
    assert [c for c in fake.calls() if c != ["devices", "-l"]] == []
    assert m.commands() == []  # no Flutter command
    assert [c for c in m.adb_calls() if c[:1] == ["-s"]] == []  # nothing to the emulator


def test_t3_a_serial_not_in_the_last_listing(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    run = phone_run(tmp_path, monkeypatch)
    arm64_ready(run.m)
    fake = user_adb(tmp_path, monkeypatch)
    client = _client(run.engine)
    _refused(client, run.run_id, SERIAL, devices.NOT_LISTED, fake, run.m)  # no listing yet
    client.get("/devices", headers=AUTH)
    _refused(client, run.run_id, "OTHER123", devices.NOT_LISTED, fake, run.m)
    _refused(client, run.run_id, "-s; rm", devices.NOT_LISTED, fake, run.m)
    run.engine.close()


def test_t3_a_run_not_at_the_result_approval_nor_delivered(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    m = make_machine(tmp_path, monkeypatch)
    arm64_ready(m)
    fake = user_adb(tmp_path, monkeypatch)
    engine = phone_engine(m.settings)
    run_id = engine.start(PHONE_IDEA)
    assert engine.view(run_id).waiting_for == "spec"
    client = _client(engine)
    client.get("/devices", headers=AUTH)
    _refused(client, run_id, SERIAL, devices.NOT_INSTALLABLE, fake, m)
    _refused(client, run_id, "factory-test", devices.NOT_INSTALLABLE, fake, m)
    resp = client.post("/runs/r-20990101-000000/install", headers=AUTH, json={"device": SERIAL})
    assert resp.status_code == 404
    engine.close()


def test_t3_a_web_app_is_refused(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    m = make_machine(tmp_path, monkeypatch)
    arm64_ready(m)
    fake = user_adb(tmp_path, monkeypatch)
    engine = Engine(m.settings)
    run_id = engine.start("a todo app")
    assert auto_approve(engine, run_id).summary.status == "delivered"
    client = _client(engine)
    client.get("/devices", headers=AUTH)
    _refused(client, run_id, SERIAL, devices.NOT_PHONE_APP, fake, m)
    engine.close()


def _git(ws: Path, *args: str) -> None:
    subprocess.run(
        ["git", "-c", "user.name=t", "-c", "user.email=t@t", *args],
        cwd=ws,
        check=True,
        capture_output=True,
    )


def test_t3_a_delivered_app_that_changed(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    run = phone_run(tmp_path, monkeypatch, deliver=True)
    arm64_ready(run.m)
    fake = user_adb(tmp_path, monkeypatch)
    client = _client(run.engine)
    client.get("/devices", headers=AUTH)
    (run.ws / "lib" / "extra.dart").write_text("// dirty\n")
    _refused(client, run.run_id, SERIAL, devices.CHANGED, fake, run.m)
    _refused(client, run.run_id, "factory-test", devices.CHANGED, fake, run.m)
    _git(run.ws, "add", "lib/extra.dart")
    _git(run.ws, "commit", "-q", "-m", "later")
    _refused(client, run.run_id, SERIAL, devices.CHANGED, fake, run.m)
    run.engine.close()


def test_t3_a_phone_install_without_arm64_warmed(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    run = phone_run(tmp_path, monkeypatch)
    fake = user_adb(tmp_path, monkeypatch)
    client = _client(run.engine)
    client.get("/devices", headers=AUTH)
    _refused(client, run.run_id, SERIAL, devices.NO_ARM64, fake, run.m)
    arm64_ready(run.m, False)
    _refused(client, run.run_id, SERIAL, devices.NO_ARM64, fake, run.m)
    run.engine.close()


def test_t3_the_ready_item_arm64_warmed(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """Green when `ready.json` has `"arm64": true`; it never blocks a run's checks."""
    from app_factory import flutter_env

    m = make_machine(tmp_path, monkeypatch)
    items = dict(flutter_env.ready_items(m.settings))
    assert items["arm64 warmed"] == flutter_env.MISSING_ARM64
    assert flutter_env.ready(m.settings) == []
    arm64_ready(m)
    assert dict(flutter_env.ready_items(m.settings))["arm64 warmed"] is None
    arm64_ready(m, False)
    assert dict(flutter_env.ready_items(m.settings))["arm64 warmed"] is not None
