"""L2 (ADR-004 section 3; 10.2, 10.4, 10.7, 10.11): the live provider, a port of Senate's
`live_models`. OpenRouter is reached only at its real URL through an injected
`httpx.MockTransport`; a local server is the stub on 127.0.0.1. No network, no key, no cost.
"""

import json
import os
from pathlib import Path

import httpx
import pytest
from langchain_core.messages import HumanMessage
from langchain_openai import ChatOpenAI
from pydantic import BaseModel, SecretStr

from app_factory import config, models
from app_factory.config import ModelServer, Settings
from app_factory.errors import SettingsError
from app_factory.runner import Engine
from app_factory.state import ShapeReply
from app_factory.types import ModelCallRecord
from stub_openai import Recorder, StubServer, mock_transport

OPENROUTER = "https://openrouter.ai/api/v1"
OR_KEY = "sk-or-test-key-1"
OR_SERVER = ModelServer("openrouter", OPENROUTER, "anthropic/big", "anthropic/small")


class ListSink:
    def __init__(self) -> None:
        self.booked: list[ModelCallRecord] = []

    def budget(self) -> str | None:
        return None

    def book(self, call: ModelCallRecord) -> None:
        self.booked.append(call)


@pytest.fixture
def env_file(tmp_path: Path) -> Path:
    path = tmp_path / "keys.env"
    path.write_text(f"OPENROUTER_API_KEY={OR_KEY}\n")
    return path


def _plain(provider: models.ModelProvider, slot: models.ModelSlot = "light") -> ListSink:
    sink = ListSink()
    reply = models.invoke_model(
        provider("shape", slot), [HumanMessage("hi")], seconds=10, what="t", role="t", sink=sink
    )
    assert reply.content == "OK"
    return sink


def _structured(provider: models.ModelProvider) -> ShapeReply:
    return models.invoke_structured(
        provider("shape", "light"),
        ShapeReply,
        [HumanMessage("an idea")],
        seconds=10,
        what="shape",
        role="shape",
        sink=ListSink(),
    )


# --- OpenRouter, through a mock transport ---


def test_openrouter_plain_and_structured(env_file: Path) -> None:
    rec = Recorder()
    provider = models.live_provider(OR_SERVER, env_file=env_file, transport=mock_transport(rec))
    sink = _plain(provider)
    assert _structured(provider).title == "Stub app"
    first = rec.seen[0]
    assert first.url == "https://openrouter.ai/api/v1/chat/completions"
    assert first.headers["authorization"] == f"Bearer {OR_KEY}"
    assert first.body["usage"] == {"include": True}
    assert first.body["model"] == "anthropic/small"
    assert sink.booked[0].server == "openrouter"


def test_slots_pick_the_models(env_file: Path) -> None:
    rec = Recorder()
    provider = models.live_provider(OR_SERVER, env_file=env_file, transport=mock_transport(rec))
    _plain(provider, "builder")
    _plain(provider, "heavy")
    _plain(provider, "light")
    assert [s.body["model"] for s in rec.seen] == [
        "anthropic/big",
        "anthropic/big",
        "anthropic/small",
    ]


def test_no_sampling_parameters_are_sent(env_file: Path) -> None:
    rec = Recorder()
    provider = models.live_provider(OR_SERVER, env_file=env_file, transport=mock_transport(rec))
    _plain(provider)
    _structured(provider)
    for seen in rec.seen:
        assert not {"temperature", "top_p", "top_k"} & set(seen.body)


def test_openrouter_gets_only_its_key(env_file: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("OPENAI_API_KEY", "sk-openai-must-not-leak")
    monkeypatch.setenv("FACTORY_MODEL_API_KEY", "local-key-must-not-leak")
    rec = Recorder()
    provider = models.live_provider(OR_SERVER, env_file=env_file, transport=mock_transport(rec))
    _plain(provider)
    assert rec.authorizations == [f"Bearer {OR_KEY}"]


def test_openrouter_without_its_key_is_refused_never_openai_key(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("OPENAI_API_KEY", "sk-openai-must-not-leak")
    rec = Recorder()
    provider = models.live_provider(
        OR_SERVER, env_file=tmp_path / "none.env", transport=mock_transport(rec)
    )
    with pytest.raises(SettingsError) as info:
        provider("shape", "light")
    assert info.value.fields == ["OPENROUTER_API_KEY"]
    assert rec.seen == []


def test_custom_without_a_key_never_gets_openai_key(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("OPENAI_API_KEY", "sk-openai-must-not-leak")
    rec = Recorder()
    server = ModelServer("custom", "http://127.0.0.1:9/v1", "m", "m")
    provider = models.live_provider(
        server, env_file=tmp_path / "none.env", transport=mock_transport(rec)
    )
    _plain(provider)
    assert rec.authorizations == ["Bearer not-needed"]


# --- hardening (10.7) ---


def test_chat_openai_is_hardened(env_file: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("OPENAI_ORG_ID", "org-must-not-be-sent")
    monkeypatch.setenv("OPENAI_PROJECT_ID", "proj-must-not-be-sent")
    monkeypatch.setenv("HTTPS_PROXY", "http://127.0.0.1:9")
    rec = Recorder()
    provider = models.live_provider(OR_SERVER, env_file=env_file, transport=mock_transport(rec))
    chat = provider("shape", "light")
    assert isinstance(chat, ChatOpenAI)
    assert chat.use_responses_api is False
    assert chat.max_retries == 0
    assert chat.temperature is None
    assert isinstance(chat.openai_api_key, SecretStr)
    assert chat.openai_api_key.get_secret_value() == OR_KEY
    for client in (chat.http_client, chat.http_async_client):
        assert isinstance(client, httpx.Client | httpx.AsyncClient)
        assert client.follow_redirects is False
        assert client.trust_env is False
    _plain(provider)
    headers = rec.seen[0].headers
    assert "openai-organization" not in headers
    assert "openai-project" not in headers


def test_redirects_are_not_followed(env_file: Path) -> None:
    seen: list[str] = []

    def handle(request: httpx.Request) -> httpx.Response:
        seen.append(str(request.url))
        return httpx.Response(307, headers={"Location": "https://evil.example.com/v1/x"})

    provider = models.live_provider(
        OR_SERVER, env_file=env_file, transport=httpx.MockTransport(handle)
    )
    with pytest.raises(Exception):  # noqa: B017 - openai's error for a 307 reply
        _plain(provider)
    assert seen == ["https://openrouter.ai/api/v1/chat/completions"]


# --- a custom (local) server: the stub over real HTTP ---


def test_custom_local_plain_and_structured(tmp_path: Path) -> None:
    with StubServer() as stub:
        server = ModelServer("custom", stub.url, "big", "small")
        provider = models.live_provider(server, env_file=tmp_path / "none.env")
        sink = _plain(provider)
        assert _structured(provider).title == "Stub app"
    assert len(stub.seen) == 2
    assert all("usage" not in s.body for s in stub.seen)
    (booked,) = sink.booked
    assert (booked.server, booked.cost_status, booked.cost_usd) == ("custom", "local", 0.0)


# --- a run's server is fixed when the run starts (10.4) ---


def _live_settings(tmp_path: Path, url: str) -> Settings:
    return Settings.from_env(
        {
            "FACTORY_DATA_DIR": str(tmp_path / "data"),
            "FACTORY_ENV_FILE": str(tmp_path / "none.env"),
            "FACTORY_MODE": "live",
            "FACTORY_MODEL_SERVER": "custom",
            "FACTORY_MODEL_BASE_URL": url,
            "FACTORY_MODEL_BUILDER": "big",
            "FACTORY_MODEL_LIGHT": "small",
        }
    )


def test_a_settings_change_applies_to_the_next_run(tmp_path: Path) -> None:
    with StubServer() as first, StubServer() as second:
        settings = _live_settings(tmp_path, first.url)
        engine = Engine(settings)
        try:
            run1 = engine.start("a todo app")
            assert engine.view(run1).waiting_for == "spec"
            config.write_model_settings(settings, ModelServer("custom", second.url, "b2", "s2"))
            view = engine.answer(run1, "spec", {"decision": "approve"}, "t")
            assert view.waiting_for == "result"
            assert len(second.seen) == 0
            run2 = engine.start("another app")
            assert engine.view(run2).waiting_for == "spec"
            stored = engine.record.model_server(run1)
            assert stored is not None and stored["base_url"] == first.url
        finally:
            engine.close()
    assert {s.body["model"] for s in first.seen} == {"big", "small"}
    # shape, overview (M22), layouts (M8)
    assert [s.body["model"] for s in second.seen] == ["s2", "s2", "s2"]


def test_a_scripted_engine_writes_no_model_server(tmp_settings: Settings) -> None:
    engine = Engine(tmp_settings)
    try:
        run_id = engine.start("an idea")
        assert engine.record.model_server(run_id) is None
    finally:
        engine.close()


# --- a real local server (free; skipped unless named) ---


class Echo(BaseModel):
    word: str


@pytest.mark.local
@pytest.mark.skipif(
    not (os.environ.get("FACTORY_TEST_LOCAL_URL") and os.environ.get("FACTORY_TEST_LOCAL_MODEL")),
    reason="set FACTORY_TEST_LOCAL_URL and FACTORY_TEST_LOCAL_MODEL to run against a local server",
)
def test_invoke_structured_against_a_real_local_server(tmp_path: Path) -> None:
    url = os.environ["FACTORY_TEST_LOCAL_URL"]
    model = os.environ["FACTORY_TEST_LOCAL_MODEL"]
    server = config.validate_model_server("custom", url, model, model)
    assert server.local, "FACTORY_TEST_LOCAL_URL must be a local server (ADR-004 10.13)"
    provider = models.live_provider(server, env_file=tmp_path / "none.env")
    sink = ListSink()
    reply = models.invoke_structured(
        provider("echo", "light"),
        Echo,
        [HumanMessage("Call the Echo tool with word set to " + json.dumps("hello") + ".")],
        seconds=120,
        what="echo",
        role="echo",
        sink=sink,
    )
    assert reply.word
    assert sink.booked[0].cost_status == "local"
