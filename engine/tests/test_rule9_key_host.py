"""L4, hard rule 9 (ADR-004 section 3, 10.2): the OpenRouter key goes only to OpenRouter.
A custom server never receives `OPENROUTER_API_KEY`: it gets `FACTORY_MODEL_API_KEY`, or
`not-needed` when that is not set. The Anthropic and OpenAI hosts get `ANTHROPIC_API_KEY` and
`OPENAI_API_KEY` only (ADR-008 section 2).

Only guard tests live here: with `-p off_rule9_key_host` (which makes `config.key_for`
return the OpenRouter key for every server) every test must fail. "OpenRouter gets its
key" and "`OPENAI_API_KEY` is never used" are in `test_m2_l2_live_provider.py`.
"""

from pathlib import Path

import pytest
from langchain_core.messages import HumanMessage

from app_factory import config, models
from app_factory.config import ModelServer
from app_factory.errors import SettingsError
from app_factory.types import ModelCallRecord
from stub_openai import Recorder, StubServer, mock_transport

OR_KEY = "sk-or-v1-must-stay-with-openrouter"
CUSTOM_KEY = "client-key-for-my-server"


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


def _call(provider: models.ModelProvider) -> None:
    models.invoke_model(
        provider("shape", "light"),
        [HumanMessage("hi")],
        seconds=10,
        what="t",
        role="t",
        sink=ListSink(),
    )


@pytest.mark.parametrize(
    "url",
    [
        "http://127.0.0.1:11434/v1",
        "http://192.168.1.20:8000/v1",
        "https://models.example.com/v1",
        "https://openrouter.ai.example.com/v1",
    ],
)
def test_key_for_a_custom_server_is_never_the_openrouter_key(url: str, env_file: Path) -> None:
    env = config.env_values(env_file)
    assert config.key_for(url, env).get_secret_value() == "not-needed"
    env_with = {**env, "FACTORY_MODEL_API_KEY": CUSTOM_KEY}
    assert config.key_for(url, env_with).get_secret_value() == CUSTOM_KEY


def test_local_stub_gets_not_needed(env_file: Path) -> None:
    with StubServer() as stub:
        provider = models.live_provider(
            ModelServer("custom", stub.url, "m", "m"), env_file=env_file
        )
        _call(provider)
    assert stub.recorder.authorizations == ["Bearer not-needed"]


def test_local_stub_gets_the_client_key(env_file: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("FACTORY_MODEL_API_KEY", CUSTOM_KEY)
    with StubServer() as stub:
        provider = models.live_provider(
            ModelServer("custom", stub.url, "m", "m"), env_file=env_file
        )
        _call(provider)
    assert stub.recorder.authorizations == [f"Bearer {CUSTOM_KEY}"]


def test_client_key_from_the_env_file(tmp_path: Path) -> None:
    env_file = tmp_path / "keys.env"
    env_file.write_text(f"OPENROUTER_API_KEY={OR_KEY}\nFACTORY_MODEL_API_KEY={CUSTOM_KEY}\n")
    rec = Recorder()
    server = ModelServer("custom", "http://10.1.2.3:8000/v1", "m", "m")
    _call(models.live_provider(server, env_file=env_file, transport=mock_transport(rec)))
    assert rec.authorizations == [f"Bearer {CUSTOM_KEY}"]


def test_remote_custom_server_never_gets_the_openrouter_key(env_file: Path) -> None:
    rec = Recorder()
    server = ModelServer("custom", "https://models.example.com/v1", "m", "m")
    _call(models.live_provider(server, env_file=env_file, transport=mock_transport(rec)))
    assert len(rec.seen) == 1
    assert all(OR_KEY not in v for s in rec.seen for v in s.headers.values())


# --- ADR-008 section 2: the Anthropic and OpenAI hosts get their own keys only ---

ANT_KEY = "sk-ant-must-stay-with-anthropic"
OAI_KEY = "sk-proj-must-stay-with-openai"
ALL_KEYS = {
    "OPENROUTER_API_KEY": OR_KEY,
    "ANTHROPIC_API_KEY": ANT_KEY,
    "OPENAI_API_KEY": OAI_KEY,
    "FACTORY_MODEL_API_KEY": CUSTOM_KEY,
}


@pytest.mark.parametrize(
    ("url", "key"),
    [("https://api.anthropic.com", ANT_KEY), ("https://api.openai.com/v1", OAI_KEY)],
)
def test_each_vendor_host_gets_its_own_key(url: str, key: str) -> None:
    assert config.key_for(url, ALL_KEYS).get_secret_value() == key


@pytest.mark.parametrize("url", ["https://api.anthropic.com", "https://api.openai.com/v1"])
def test_a_vendor_host_without_its_key_is_refused(url: str) -> None:
    env = {"OPENROUTER_API_KEY": OR_KEY, "FACTORY_MODEL_API_KEY": CUSTOM_KEY}
    with pytest.raises(SettingsError):
        config.key_for(url, env)


def test_the_openai_server_sends_only_the_openai_key(tmp_path: Path) -> None:
    env_file = tmp_path / "keys.env"
    env_file.write_text("".join(f"{k}={v}\n" for k, v in ALL_KEYS.items()))
    rec = Recorder()
    server = ModelServer("openai", "https://api.openai.com/v1", "m", "m")
    _call(models.live_provider(server, env_file=env_file, transport=mock_transport(rec)))
    assert rec.authorizations == [f"Bearer {OAI_KEY}"]
