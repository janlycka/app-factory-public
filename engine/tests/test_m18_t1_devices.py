"""T1 (ADR-021 section 1): `GET /devices` lists the factory emulator when the ready list is
green, and each device of the user's `adb devices -l` with model, kind and state. The
user's `adb` comes from `ANDROID_HOME`, else `PATH`, resolved to an absolute path; it runs
with the allow-listed environment (real `HOME`, fixed `PATH`, `LANG`, no
`ANDROID_ADB_SERVER_PORT`, no key, never the factory's `adb-home`: tested in
`test_rule9_user_adb.py`, the switch-off pair's target). A serial that fails
`^[A-Za-z0-9._:-]+$` or starts with `-` is left out, and so is the user's view of
`emulator-5584`. mDNS names count as wifi."""

import shutil
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient

from app_factory import api, devices, flutter_env, graph
from app_factory.runner import Engine
from devices_fakes import DEVICES, MDNS, SERIAL, WIFI, user_adb
from flutter_fakes import make_machine

TOKEN = "t" * 40
AUTH = {"Authorization": f"Bearer {TOKEN}"}


def _get(engine: Engine) -> dict[str, Any]:
    client = TestClient(api.create_app(engine, engine.record, TOKEN, graph.graph_description()))
    resp = client.get("/devices", headers=AUTH)
    assert resp.status_code == 200, resp.text
    return resp.json()


def test_t1_the_factory_emulator_and_the_users_devices_are_listed(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    m = make_machine(tmp_path, monkeypatch)
    fake = user_adb(tmp_path, monkeypatch)
    engine = Engine(m.settings)
    try:
        body = _get(engine)
    finally:
        engine.close()
    assert body["adb"] is True
    assert body["devices"] == [
        {
            "id": "factory-test",
            "kind": "emulator",
            "model": "factory-test",
            "state": "device",
            "factory": True,
        },
        {"id": SERIAL, "kind": "usb", "model": "SM F731B", "state": "device", "factory": False},
        {"id": WIFI, "kind": "wifi", "model": "Pixel 7", "state": "device", "factory": False},
        {"id": MDNS, "kind": "wifi", "model": "Pixel 7a", "state": "device", "factory": False},
        {
            "id": "emulator-5554",
            "kind": "emulator",
            "model": "sdk gphone64 x86 64",
            "state": "device",
            "factory": False,
        },
        {"id": "XYZ987", "kind": "usb", "model": "", "state": "unauthorized", "factory": False},
    ]
    assert fake.calls() == [["devices", "-l"]]


def test_t1_no_factory_emulator_when_the_ready_list_is_not_green(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    m = make_machine(tmp_path, monkeypatch)
    user_adb(tmp_path, monkeypatch)
    monkeypatch.setattr(flutter_env, "KVM", tmp_path / "no-kvm")
    listed = devices.DeviceService(Engine(m.settings)).devices()
    assert next(d["id"] for d in listed["devices"]) == SERIAL


def test_t1_the_users_adb_from_path_without_android_home(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    m = make_machine(tmp_path, monkeypatch)
    fake = user_adb(tmp_path, monkeypatch, via="PATH")
    found = devices.user_adb(m.settings)
    assert found == fake.path.resolve()
    assert found is not None and found.is_absolute()
    devices.DeviceService(Engine(m.settings)).devices()
    assert fake.calls() == [["devices", "-l"]]


def test_t1_an_adb_inside_the_workspaces_folder_is_refused(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    m = make_machine(tmp_path, monkeypatch)
    fake = user_adb(tmp_path, monkeypatch)
    planted = m.settings.workspaces_dir / "r-x" / "sdk"
    (planted / "platform-tools").mkdir(parents=True)
    (planted / "platform-tools" / "adb").symlink_to(fake.path)  # a link planted there
    monkeypatch.setenv("ANDROID_HOME", str(planted))
    monkeypatch.setenv("PATH", "/nowhere")
    assert devices.user_adb(m.settings) is None
    (planted / "platform-tools" / "adb").unlink()
    shutil.copy(fake.path, planted / "platform-tools" / "adb")  # a real file there
    assert devices.user_adb(m.settings) is None
    listed = devices.DeviceService(Engine(m.settings)).devices()
    assert listed["adb"] is False
    assert [d["id"] for d in listed["devices"]] == ["factory-test"]
    assert fake.calls() == []


def test_t1_bad_serials_and_the_factory_serial_are_left_out() -> None:
    text = "\n".join(
        [
            "List of devices attached",
            "* daemon started successfully",
            "-evil device model:x",
            "a;b device model:x",
            "emulator-5584 device model:sdk",
            "factory-test device model:x",
            "ok.serial_1 device model:Good_One",
            *DEVICES[:1],
            "",
        ]
    )
    found = devices.parse_devices(text)
    assert [d.id for d in found] == ["ok.serial_1", SERIAL]
    assert found[0].kind == "usb" and found[0].model == "Good One"


def test_t1_kinds() -> None:
    assert devices.kind_of("192.168.1.20:5555") == "wifi"
    assert devices.kind_of(MDNS) == "wifi"
    assert devices.kind_of("emulator-5554") == "emulator"
    assert devices.kind_of(SERIAL) == "usb"
