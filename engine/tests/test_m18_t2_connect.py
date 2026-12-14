"""T2 (ADR-021 section 1): `POST /devices/connect` runs `adb connect host:port` only for an
IPv4 dotted quad in 10/8, 172.16/12 or 192.168/16 and a port from 1 to 65535. A name,
`localhost`, 127/8, a public address, IPv6, or anything with a space or `;` is refused
before `adb` runs."""

from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient

from app_factory import api, devices, graph
from app_factory.runner import Engine
from devices_fakes import user_adb
from flutter_fakes import make_machine

TOKEN = "t" * 40
AUTH = {"Authorization": f"Bearer {TOKEN}"}


@pytest.fixture
def setup(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Any:
    m = make_machine(tmp_path, monkeypatch)
    fake = user_adb(tmp_path, monkeypatch, {"devices": []})
    engine = Engine(m.settings)
    client = TestClient(api.create_app(engine, engine.record, TOKEN, graph.graph_description()))
    yield client, fake
    engine.close()


@pytest.mark.parametrize(
    ("host", "port"),
    [("10.0.0.7", 5555), ("172.16.0.1", 1), ("172.31.255.254", 65535), ("192.168.1.20", 41234)],
)
def test_t2_a_private_address_is_connected(setup: Any, host: str, port: int) -> None:
    client, fake = setup
    resp = client.post("/devices/connect", headers=AUTH, json={"host": host, "port": port})
    assert resp.status_code == 200, resp.text
    body = resp.json()
    assert body["ok"] is True and body["reason"] is None
    assert "devices" in body
    assert fake.calls()[0] == ["connect", f"{host}:{port}"]


@pytest.mark.parametrize(
    ("host", "port"),
    [
        ("phone.local", 5555),
        ("localhost", 5555),
        ("127.0.0.1", 5555),
        ("127.1.2.3", 5555),
        ("8.8.8.8", 5555),
        ("172.32.0.1", 5555),
        ("11.0.0.1", 5555),
        ("::1", 5555),
        ("fe80::1", 5555),
        ("192.168.1.20 ", 5555),
        ("192.168.1.20;rm -rf ~", 5555),
        ("192.168.1.20 5555", 5555),
        ("192.168.001.020", 5555),
        ("-192.168.1.20", 5555),
        ("192.168.1.20", 0),
        ("192.168.1.20", 65536),
        ("192.168.1.20", -1),
    ],
)
def test_t2_anything_else_is_refused_before_adb(setup: Any, host: str, port: int) -> None:
    client, fake = setup
    resp = client.post("/devices/connect", headers=AUTH, json={"host": host, "port": port})
    assert resp.status_code == 409, resp.text
    assert resp.json()["detail"]["error"] == devices.BAD_ADDRESS
    assert fake.calls() == []


def test_t2_a_port_that_is_not_a_number_is_refused(setup: Any) -> None:
    client, fake = setup
    resp = client.post(
        "/devices/connect", headers=AUTH, json={"host": "192.168.1.20", "port": "5555;x"}
    )
    assert resp.status_code == 422
    assert fake.calls() == []


def test_t2_a_failed_connect_gives_a_fixed_reason(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    m = make_machine(tmp_path, monkeypatch)
    user_adb(tmp_path, monkeypatch, {"connect": "failed to connect to '192.168.1.20:5555': x"})
    result = devices.DeviceService(Engine(m.settings)).connect("192.168.1.20", 5555)
    assert result["ok"] is False
    assert result["reason"] == devices.NOT_CONNECTED
