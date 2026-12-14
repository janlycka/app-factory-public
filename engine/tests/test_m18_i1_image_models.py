"""I1, I2 (ADR-021 section 4): the image models of the engine's model server and the
`icon_model` setting.

I1: the image models are the `/models` entries whose `architecture.output_modalities` or
`output_modalities` holds `image`, read through the pinned client with a 10 s deadline; the
default is the first whose id holds `gpt`, else the first. With none, or `/models` failing,
there is no icon and the fixed line (the run part is in `test_m18_i3_icon_stage.py`).

I2: `GET /settings/icon-models` gives the list and the choice; `PUT /settings/icon-model`
stores `icon_model` (empty: the default; a value not in the list refused, any value
refused when `/models` does not answer). `PUT /settings/models` is unchanged.
"""

import contextlib
import json
import time
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import httpx
import pytest
from fastapi.testclient import TestClient

from app_factory import api, caps, graph, icons, models
from app_factory.config import Settings
from app_factory.errors import HostNotAllowedError
from app_factory.runner import Engine
from icon_fakes import GPT, GROK, LOCAL, MODELS, FakeServer, chat_reply, source

TOKEN = "t" * 40
AUTH = {"Authorization": f"Bearer {TOKEN}"}


@pytest.fixture
def env_file(tmp_path: Path) -> Path:
    path = tmp_path / "keys.env"
    path.write_text("FACTORY_MODEL_API_KEY=sk-local\n")
    return path


# --- I1: the list ---


def test_i1_image_models_are_those_with_image_output(env_file: Path) -> None:
    srv = FakeServer()
    assert source(srv, env_file).image_models(None) == [GROK, GPT, "flux/one"]
    assert srv.paths() == ["GET /v1/models"]
    assert srv.seen[0].headers["authorization"] == "Bearer sk-local"


def test_i1_the_default_is_the_first_gpt_else_the_first() -> None:
    assert icons.default_model([GROK, GPT, "flux/one"]) == GPT
    assert icons.default_model([GROK, "flux/one"]) == GROK
    assert icons.default_model([]) is None


def test_i1_odd_entries_are_left_out() -> None:
    data = {
        "data": [
            {"id": "a", "architecture": {"output_modalities": "image"}},
            {"id": 3, "output_modalities": ["image"]},
            {"id": "b", "architecture": None, "output_modalities": ["image"]},
            {"id": "", "output_modalities": ["image"]},
            {"id": "c d", "output_modalities": ["image"]},
            "x",
        ]
    }
    assert icons.image_models_of(data) == ["b"]
    assert icons.image_models_of({"data": "no"}) == []
    assert icons.image_models_of([]) == []


@pytest.mark.parametrize("status", [401, 404, 500])
def test_i1_a_failing_models_route_is_no_answer(env_file: Path, status: int) -> None:
    srv = FakeServer(models_status=status)
    assert source(srv, env_file).image_models(None) is None


def test_i1_the_list_has_a_10_s_deadline(env_file: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    def slow(request: httpx.Request) -> httpx.Response:
        time.sleep(1.0)
        return httpx.Response(200, json={"data": MODELS})

    monkeypatch.setattr(icons, "LIST_SECONDS", 0.2)
    src = icons.LiveIconSource(env_file, transport=httpx.MockTransport(slow), server=LOCAL)
    started = time.monotonic()
    assert src.image_models(None) is None
    assert time.monotonic() - started < 0.8
    assert icons.LIST_SECONDS == 0.2  # patched; the real value:
    monkeypatch.undo()
    assert icons.LIST_SECONDS == 10.0


def test_i1_the_list_goes_through_the_pinned_client(env_file: Path) -> None:
    client = icons.image_client(LOCAL, transport=FakeServer().transport())
    with pytest.raises(HostNotAllowedError):
        client.get("https://elsewhere.example.net/v1/models")
    assert client.follow_redirects is False and client.trust_env is False
    assert icons.image_client.__module__ == "app_factory.icons"
    assert models._http_clients  # the same pinning as every model call


def test_i1_a_run_with_no_server_has_no_answer(env_file: Path) -> None:
    src = icons.LiveIconSource(env_file, transport=FakeServer().transport())
    assert src.image_models(None) is None


# --- I2: the setting and its routes ---


@pytest.fixture
def served(tmp_path: Path, env_file: Path) -> Iterator[tuple[TestClient, FakeServer, Engine]]:
    settings = Settings.for_data_dir(tmp_path / "data", env_file=env_file)
    srv = FakeServer()
    engine = Engine(settings, icons=source(srv, env_file))
    client = TestClient(api.create_app(engine, engine.record, TOKEN, graph.graph_description()))
    yield client, srv, engine
    engine.close()


def _get(client: TestClient) -> dict[str, Any]:
    resp = client.get("/settings/icon-models", headers=AUTH)
    assert resp.status_code == 200, resp.text
    return resp.json()


def test_i2_get_gives_the_list_and_the_default(served: Any) -> None:
    client, _srv, _engine = served
    body = _get(client)
    assert [m["id"] for m in body["models"]] == [GROK, GPT, "flux/one"]
    assert body["model"] == GPT and body["default"] == GPT
    assert body["source"] == "default" and body["answered"] is True
    assert body["line"] is None


def test_i2_put_stores_a_listed_model_and_empty_means_the_default(served: Any) -> None:
    client, _srv, engine = served
    resp = client.put("/settings/icon-model", headers=AUTH, json={"model": GROK})
    assert resp.status_code == 200, resp.text
    assert resp.json()["model"] == GROK and resp.json()["source"] == "settings"
    path = engine.settings.icon_model_path
    assert json.loads(path.read_text()) == {"icon_model": GROK}
    assert path.stat().st_mode & 0o777 == 0o600
    assert _get(client)["model"] == GROK
    resp = client.put("/settings/icon-model", headers=AUTH, json={"model": ""})
    assert resp.status_code == 200
    assert resp.json()["model"] == GPT and resp.json()["source"] == "default"
    assert not path.exists()


def test_i2_a_model_not_in_the_list_is_refused(served: Any) -> None:
    client, _srv, engine = served
    resp = client.put(
        "/settings/icon-model", headers=AUTH, json={"model": "anthropic/claude-haiku-5.5"}
    )
    assert resp.status_code == 422
    assert resp.json()["detail"] == {"error": "invalid settings", "fields": ["model"]}
    assert not engine.settings.icon_model_path.exists()
    resp = client.put("/settings/icon-model", headers=AUTH, json={"model": GPT, "key": "x"})
    assert resp.status_code == 422


def test_i2_any_value_is_refused_when_models_does_not_answer(served: Any) -> None:
    client, srv, engine = served
    srv.models_status = 503
    resp = client.put("/settings/icon-model", headers=AUTH, json={"model": GPT})
    assert resp.status_code == 409
    assert resp.json()["detail"] == {"error": "the model server did not answer"}
    assert not engine.settings.icon_model_path.exists()
    body = _get(client)
    assert body["models"] == [] and body["answered"] is False
    assert body["line"] == icons.NO_IMAGE_MODEL


def test_i2_a_jpeg_model_is_marked(served: Any) -> None:
    client, _srv, engine = served
    engine.record.create_run("r-20261209-aaaaaa", "an idea", caps.Caps())
    engine.record.append_event(
        "r-20261209-aaaaaa", "icon", "icon", {"model": GROK, "drawn": False, "jpeg": True}
    )
    body = _get(client)
    marks = {m["id"]: m["jpeg"] for m in body["models"]}
    assert marks == {GROK: True, GPT: False, "flux/one": False}


def test_i2_put_settings_models_is_unchanged(served: Any) -> None:
    client, _srv, _engine = served
    assert set(api.ModelSettingsBody.model_fields) == {
        "server", "base_url", "builder_model", "light_model",
    }  # fmt: skip
    resp = client.put(
        "/settings/models",
        headers=AUTH,
        json={"server": "custom", "base_url": "http://127.0.0.1:1/v1", "builder_model": "a",
              "light_model": "b", "icon_model": GPT},
    )  # fmt: skip
    assert resp.status_code == 422


def test_i2_an_engine_without_icons_answers_404(tmp_path: Path) -> None:
    class Bare:
        pass

    app = api.create_app(Bare(), None, TOKEN, graph.graph_description())  # type: ignore[arg-type]
    client = TestClient(app)
    assert client.get("/settings/icon-models", headers=AUTH).status_code == 404


# --- M18 close-out item 6: the image client is closed ---


def _closing(monkeypatch: pytest.MonkeyPatch) -> list[str]:
    """`icons.image_client` made to give a client that records its `close`."""
    closed: list[str] = []
    real = icons.image_client

    def spy(server: Any, *, transport: Any = None) -> httpx.Client:
        client = real(server, transport=transport)
        inner = client.close

        def close() -> None:
            closed.append("close")
            inner()

        client.close = close  # type: ignore[method-assign]
        return client

    monkeypatch.setattr(icons, "image_client", spy)
    return closed


@pytest.mark.parametrize("status", [200, 500])
def test_i1_the_list_closes_its_client(
    env_file: Path, monkeypatch: pytest.MonkeyPatch, status: int
) -> None:
    closed = _closing(monkeypatch)
    source(FakeServer(models_status=status), env_file).image_models(None)
    assert closed == ["close"]


def test_i1_the_list_closes_its_client_past_the_deadline(
    env_file: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    def slow(request: httpx.Request) -> httpx.Response:
        time.sleep(0.5)
        return httpx.Response(200, json={"data": MODELS})

    closed = _closing(monkeypatch)
    monkeypatch.setattr(icons, "LIST_SECONDS", 0.1)
    src = icons.LiveIconSource(env_file, transport=httpx.MockTransport(slow), server=LOCAL)
    assert src.image_models(None) is None
    assert closed == ["close"]


class _Sink:
    def budget(self) -> str | None:
        return None

    def book(self, call: Any) -> None:
        pass


@pytest.mark.parametrize("status", [200, 400])
def test_i1_a_drawing_closes_its_client(
    env_file: Path, monkeypatch: pytest.MonkeyPatch, status: int
) -> None:
    closed = _closing(monkeypatch)
    srv = FakeServer(chat=lambda r: httpx.Response(status, json=chat_reply()))
    with contextlib.suppress(Exception):
        source(srv, env_file).draw(None, GPT, "an icon", sink=_Sink())
    assert closed == ["close"]
