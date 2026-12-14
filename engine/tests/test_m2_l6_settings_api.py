"""L6 (ADR-004 section 5; 10.5, 10.10): `GET/PUT/DELETE /settings/models`,
`POST /settings/models/test`, `/info`'s server, and `factory settings`. No route ever
returns a key. The real engine behind the API; the stub stands in for a local server."""

import json
import sqlite3
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient

from app_factory import api, graph
from app_factory.config import Settings
from app_factory.runner import Engine
from proc import run_factory
from stub_openai import Recorder, StubServer, mock_transport

TOKEN = "t" * 40
AUTH = {"Authorization": f"Bearer {TOKEN}"}
OR_KEY = "sk-or-v1-never-in-an-answer"
CLIENT_KEY = "client-key-never-in-an-answer"
LOCAL = {
    "server": "custom",
    "base_url": "http://127.0.0.1:11434/v1",
    "builder_model": "qwen3-coder:30b",
    "light_model": "qwen3:8b",
}


def _settings(tmp_path: Path, mode: str = "live", **extra: str) -> Settings:
    env_file = tmp_path / "keys.env"
    env_file.write_text(f"OPENROUTER_API_KEY={OR_KEY}\nFACTORY_MODEL_API_KEY={CLIENT_KEY}\n")
    return Settings.from_env(
        {
            "FACTORY_DATA_DIR": str(tmp_path / "data"),
            "FACTORY_ENV_FILE": str(env_file),
            "FACTORY_MODE": mode,
            **extra,
        }
    )


@pytest.fixture
def make_client(tmp_path: Path) -> Iterator[Any]:
    engines: list[Engine] = []

    def make(settings: Settings, **kwargs: Any) -> tuple[TestClient, Engine]:
        engine = Engine(settings, **kwargs)
        engines.append(engine)
        app = api.create_app(
            engine, engine.record, TOKEN, graph.graph_description(), mode=settings.mode
        )
        return TestClient(app), engine

    yield make
    for e in engines:
        e.close()


def _no_key(body: object) -> None:
    text = json.dumps(body)
    assert OR_KEY not in text
    assert CLIENT_KEY not in text


def test_get_defaults_to_openrouter_from_env(tmp_path: Path, make_client: Any) -> None:
    client, _ = make_client(_settings(tmp_path))
    resp = client.get("/settings/models", headers=AUTH)
    assert resp.status_code == 200
    assert resp.json() == {
        "mode": "live",
        "server": "openrouter",
        "base_url": "https://openrouter.ai/api/v1",
        "builder_model": "anthropic/claude-sonnet-5.5",
        "light_model": "anthropic/claude-haiku-5.5",
        "local": False,
        "key_present": True,
        "source": "env",
    }
    _no_key(resp.json())


def test_put_then_get_then_delete(tmp_path: Path, make_client: Any) -> None:
    settings = _settings(tmp_path)
    client, _ = make_client(settings)
    resp = client.put("/settings/models", headers=AUTH, json=LOCAL)
    assert resp.status_code == 200
    assert resp.json() == {
        "mode": "live",
        **LOCAL,
        "local": True,
        "key_present": True,
        "source": "settings",
    }
    assert client.get("/settings/models", headers=AUTH).json() == resp.json()
    assert settings.model_settings_path.is_file()
    info = client.get("/info", headers=AUTH).json()
    assert (info["server"], info["local"]) == ("custom", True)
    gone = client.delete("/settings/models", headers=AUTH)
    assert gone.status_code == 200
    assert gone.json()["source"] == "env"
    assert gone.json()["server"] == "openrouter"
    assert not settings.model_settings_path.exists()
    _no_key([resp.json(), gone.json(), info])


@pytest.mark.parametrize("extra", [{"key": "sk-x"}, {"api_key": "sk-x"}])
def test_a_key_field_is_refused(tmp_path: Path, make_client: Any, extra: dict[str, str]) -> None:
    settings = _settings(tmp_path)
    client, _ = make_client(settings)
    resp = client.put("/settings/models", headers=AUTH, json={**LOCAL, **extra})
    assert resp.status_code == 422
    assert resp.json()["detail"]["error"] == "invalid request"
    assert "sk-x" not in resp.text
    assert "key" not in json.dumps(resp.json()["detail"]["fields"])
    assert not settings.model_settings_path.exists()


def test_put_needs_all_four_fields(tmp_path: Path, make_client: Any) -> None:
    client, _ = make_client(_settings(tmp_path))
    body = {k: v for k, v in LOCAL.items() if k != "light_model"}
    resp = client.put("/settings/models", headers=AUTH, json=body)
    assert resp.status_code == 422
    assert resp.json()["detail"]["fields"] == [{"loc": ["body", "light_model"], "type": "missing"}]


def test_invalid_settings_name_the_field_never_the_value(tmp_path: Path, make_client: Any) -> None:
    settings = _settings(tmp_path)
    client, _ = make_client(settings)
    body = {**LOCAL, "base_url": "http://secret-host.example.com/v1", "light_model": "a b"}
    resp = client.put("/settings/models", headers=AUTH, json=body)
    assert resp.status_code == 422
    assert resp.json() == {
        "detail": {"error": "invalid settings", "fields": ["base_url", "light_model"]}
    }
    assert "secret-host" not in resp.text
    assert not settings.model_settings_path.exists()


def test_connection_test_is_refused_in_scripted_mode(tmp_path: Path, make_client: Any) -> None:
    client, _ = make_client(_settings(tmp_path, mode="scripted"))
    resp = client.post("/settings/models/test", headers=AUTH)
    assert resp.status_code == 409
    assert resp.json() == {"detail": {"error": "scripted mode"}}
    info = client.get("/info", headers=AUTH).json()
    assert (info["mode"], info["server"], info["local"]) == ("scripted", "scripted", False)


def test_connection_test_against_the_stub(tmp_path: Path, make_client: Any) -> None:
    with StubServer() as stub:
        settings = _settings(tmp_path)
        client, engine = make_client(settings)
        client.put("/settings/models", headers=AUTH, json={**LOCAL, "base_url": stub.url})
        resp = client.post("/settings/models/test", headers=AUTH)
        assert resp.status_code == 200
        body = resp.json()
        assert set(body) == {"ok", "model_id", "duration_ms", "error"}
        assert (body["ok"], body["model_id"], body["error"]) == (True, "qwen3:8b", None)
        assert stub.recorder.authorizations == [f"Bearer {CLIENT_KEY}"]
        assert stub.seen[0].body["messages"][-1]["content"] == "Reply with OK."
        again = client.post("/settings/models/test", headers=AUTH)
        assert again.status_code == 429
        assert again.json() == {"detail": {"error": "too soon"}}
        assert len(stub.seen) == 1
    with sqlite3.connect(settings.record_path) as conn:
        rows = conn.execute(
            "SELECT run_id, stage, round, attempt, server, cost_status FROM model_calls"
        ).fetchall()
        events = conn.execute("SELECT COUNT(*) FROM events").fetchone()
    assert rows == [("settings-test", "settings-test", 0, 0, "custom", "local")]
    assert events == (0,)
    assert engine.runs() == []
    _no_key(body)


def test_connection_test_reports_a_401_as_not_ok(tmp_path: Path, make_client: Any) -> None:
    with StubServer(status=401) as stub:
        client, _ = make_client(_settings(tmp_path))
        client.put("/settings/models", headers=AUTH, json={**LOCAL, "base_url": stub.url})
        resp = client.post("/settings/models/test", headers=AUTH)
    assert resp.status_code == 200
    assert resp.json()["ok"] is False
    assert resp.json()["error"] == "AuthenticationError"


def test_connection_test_reports_an_unreachable_server(tmp_path: Path, make_client: Any) -> None:
    with StubServer() as stub:
        url = stub.url
    client, _ = make_client(_settings(tmp_path))
    client.put("/settings/models", headers=AUTH, json={**LOCAL, "base_url": url})
    resp = client.post("/settings/models/test", headers=AUTH)
    assert resp.status_code == 200
    assert resp.json()["ok"] is False
    assert resp.json()["error"] == "APIConnectionError"


def test_connection_test_to_openrouter_through_a_mock(tmp_path: Path, make_client: Any) -> None:
    rec = Recorder()
    client, _ = make_client(_settings(tmp_path), http_transport=mock_transport(rec, cost=0.0001))
    resp = client.post("/settings/models/test", headers=AUTH)
    assert resp.json()["ok"] is True
    assert rec.authorizations == [f"Bearer {OR_KEY}"]
    _no_key(resp.json())


def test_connection_test_without_the_openrouter_key(tmp_path: Path, make_client: Any) -> None:
    settings = Settings.from_env(
        {
            "FACTORY_DATA_DIR": str(tmp_path / "data"),
            "FACTORY_ENV_FILE": str(tmp_path / "none.env"),
            "FACTORY_MODE": "live",
        }
    )
    rec = Recorder()
    client, _ = make_client(settings, http_transport=mock_transport(rec))
    assert client.get("/settings/models", headers=AUTH).json()["key_present"] is False
    resp = client.post("/settings/models/test", headers=AUTH)
    assert resp.status_code == 422
    assert resp.json() == {
        "detail": {"error": "invalid settings", "fields": ["OPENROUTER_API_KEY"]}
    }
    assert rec.seen == []


def test_settings_routes_need_the_token(tmp_path: Path, make_client: Any) -> None:
    client, _ = make_client(_settings(tmp_path))
    for method, path in [
        ("GET", "/settings/models"),
        ("PUT", "/settings/models"),
        ("DELETE", "/settings/models"),
        ("POST", "/settings/models/test"),
    ]:
        assert client.request(method, path).status_code == 401


def test_no_route_returns_a_key(tmp_path: Path, make_client: Any) -> None:
    client, _ = make_client(_settings(tmp_path))
    for path in ["/info", "/settings/models", "/runs", "/graph", "/rules"]:
        resp = client.get(path, headers=AUTH)
        assert resp.status_code == 200, path
        _no_key(resp.text)


# --- the CLI ---


def test_factory_settings_prints_each_field_and_no_key(tmp_path: Path) -> None:
    data = tmp_path / "data"
    (tmp_path / ".env").write_text(
        f"OPENROUTER_API_KEY={OR_KEY}\nFACTORY_MODEL_API_KEY={CLIENT_KEY}\n"
        "FACTORY_MODE=live\nFACTORY_MODEL_SERVER=custom\n"
        "FACTORY_MODEL_BASE_URL=http://192.168.1.20:11434/v1\n"
        "FACTORY_MODEL_BUILDER=big\nFACTORY_MODEL_LIGHT=small\n"
    )
    done = run_factory(["settings"], data)
    assert done.returncode == 0, done.stderr
    assert done.stdout.splitlines() == [
        "mode: live",
        "server: custom",
        "base_url: http://192.168.1.20:11434/v1",
        "builder_model: big",
        "light_model: small",
        "local: true",
        "key_present: true",
        "source: env",
    ]
    assert OR_KEY not in done.stdout + done.stderr
    assert CLIENT_KEY not in done.stdout + done.stderr


def test_factory_settings_names_a_bad_variable(tmp_path: Path) -> None:
    done = run_factory(
        ["settings"],
        tmp_path / "data",
        {"FACTORY_MODEL_SERVER": "custom", "FACTORY_MODEL_BASE_URL": "http://leak.example/v1"},
    )
    assert done.returncode == 2
    assert "FACTORY_MODEL_BASE_URL" in done.stderr
    assert "leak.example" not in done.stderr
