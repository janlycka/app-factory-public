"""L9 (ADR-008 sections 1, 2): the server kinds `anthropic` and `openai`. Fixed base URLs,
defaults, `key_for` and `key_present` by host, the two keys read from the env file and
stripped from children, the settings file and `PUT /settings/models`. No network, no key.
The guard cases for `off_rule9_key_host` are in `test_rule9_key_host.py`."""

from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient

from app_factory import api, config, graph
from app_factory.config import ModelServer, Settings
from app_factory.errors import SettingsError
from app_factory.runner import Engine

ANTHROPIC = "https://api.anthropic.com"
OPENAI = "https://api.openai.com/v1"
ANT_KEY = "sk-ant-test-never-shown"
OAI_KEY = "sk-proj-test-never-shown"
OR_KEY = "sk-or-v1-test"
TOKEN = "t" * 40
AUTH = {"Authorization": f"Bearer {TOKEN}"}


def _env_file(tmp_path: Path, text: str) -> Path:
    path = tmp_path / "keys.env"
    path.write_text(text)
    return path


# --- fixed URLs and defaults ---


def test_anthropic_from_env_uses_the_fixed_url_and_the_defaults() -> None:
    server = config.model_server_from_env({"FACTORY_MODEL_SERVER": "anthropic"})
    assert server == ModelServer("anthropic", ANTHROPIC, "claude-opus-5-5", "claude-haiku-5-5")
    assert not server.local


def test_anthropic_base_url_may_be_given_if_it_is_the_fixed_one() -> None:
    server = config.model_server_from_env(
        {"FACTORY_MODEL_SERVER": "anthropic", "FACTORY_MODEL_BASE_URL": ANTHROPIC}
    )
    assert server.base_url == ANTHROPIC


def test_openai_needs_both_model_ids() -> None:
    with pytest.raises(SettingsError) as info:
        config.model_server_from_env({"FACTORY_MODEL_SERVER": "openai"})
    assert info.value.fields == ["FACTORY_MODEL_BUILDER", "FACTORY_MODEL_LIGHT"]
    server = config.model_server_from_env(
        {
            "FACTORY_MODEL_SERVER": "openai",
            "FACTORY_MODEL_BUILDER": "gpt-big",
            "FACTORY_MODEL_LIGHT": "gpt-small",
        }
    )
    assert server == ModelServer("openai", OPENAI, "gpt-big", "gpt-small")


@pytest.mark.parametrize(
    ("kind", "url"),
    [
        ("anthropic", "https://api.anthropic.com/v1"),
        ("anthropic", "https://api.anthropic.com/"),
        ("anthropic", "https://openrouter.ai/api/v1"),
        ("anthropic", "https://models.example.com"),
        ("anthropic", "http://127.0.0.1:11434/v1"),
        ("openai", "https://api.openai.com"),
        ("openai", "https://api.openai.com/v2"),
        ("openai", ANTHROPIC),
        ("openai", "http://192.168.1.5:8000/v1"),
    ],
)
def test_another_url_is_refused_for_a_fixed_server(kind: str, url: str) -> None:
    with pytest.raises(SettingsError) as info:
        config.validate_model_server(kind, url, "m", "m")
    assert info.value.fields == ["base_url"]
    assert url not in str(info.value)


@pytest.mark.parametrize(
    "url",
    [
        ANTHROPIC,
        "https://api.anthropic.com/v1",
        "https://API.Anthropic.com:443/v1",
        OPENAI,
        "https://api.openai.com/",
        "https://api.openai.com:8443/v1",
    ],
)
def test_a_custom_server_on_either_host_is_refused(url: str) -> None:
    with pytest.raises(SettingsError) as info:
        config.validate_model_server("custom", url, "m", "m")
    assert info.value.fields == ["base_url"]


def test_both_kinds_are_accepted_and_others_refused() -> None:
    assert config.validate_model_server("anthropic", ANTHROPIC, "a", "b").server == "anthropic"
    assert config.validate_model_server("openai", OPENAI, "a", "b").server == "openai"
    with pytest.raises(SettingsError) as info:
        config.validate_model_server("claude", ANTHROPIC, "a", "b")
    assert info.value.fields == ["server"]


# --- keys by host ---


def test_key_for_picks_by_host_and_names_a_missing_key() -> None:
    env = {
        "ANTHROPIC_API_KEY": ANT_KEY,
        "OPENAI_API_KEY": OAI_KEY,
        "OPENROUTER_API_KEY": OR_KEY,
        "FACTORY_MODEL_API_KEY": "client",
    }
    assert config.key_for(ANTHROPIC, env).get_secret_value() == ANT_KEY
    assert config.key_for(OPENAI, env).get_secret_value() == OAI_KEY
    assert config.key_for("https://openrouter.ai/api/v1", env).get_secret_value() == OR_KEY
    assert config.key_for("https://models.example.com/v1", env).get_secret_value() == "client"
    with pytest.raises(SettingsError) as info:
        config.key_for(ANTHROPIC, {"OPENAI_API_KEY": OAI_KEY, "OPENROUTER_API_KEY": OR_KEY})
    assert info.value.fields == ["ANTHROPIC_API_KEY"]
    with pytest.raises(SettingsError) as info:
        config.key_for(OPENAI, {"ANTHROPIC_API_KEY": ANT_KEY, "OPENROUTER_API_KEY": OR_KEY})
    assert info.value.fields == ["OPENAI_API_KEY"]


def test_key_present_by_host() -> None:
    assert config.key_present(ANTHROPIC, {"ANTHROPIC_API_KEY": ANT_KEY})
    assert not config.key_present(ANTHROPIC, {"OPENAI_API_KEY": OAI_KEY})
    assert config.key_present(OPENAI, {"OPENAI_API_KEY": OAI_KEY})
    assert not config.key_present(OPENAI, {"ANTHROPIC_API_KEY": ANT_KEY, "OPENROUTER_API_KEY": "x"})


def test_both_keys_are_read_from_the_env_file(tmp_path: Path) -> None:
    env_file = _env_file(tmp_path, f"ANTHROPIC_API_KEY={ANT_KEY}\nOPENAI_API_KEY={OAI_KEY}\n")
    values = config.env_values(env_file, {})
    assert values["ANTHROPIC_API_KEY"] == ANT_KEY
    assert values["OPENAI_API_KEY"] == OAI_KEY


def test_other_anthropic_or_openai_variables_are_not_read_from_the_file(tmp_path: Path) -> None:
    env_file = _env_file(tmp_path, "ANTHROPIC_BASE_URL=https://x.example\nOPENAI_ORG_ID=o\n")
    assert config.env_values(env_file, {}) == {}


def test_both_keys_are_secret_names_and_stripped_from_children() -> None:
    assert config.is_secret_name("ANTHROPIC_API_KEY")
    assert config.is_secret_name("OPENAI_API_KEY")
    assert {"ANTHROPIC_API_KEY", "OPENAI_API_KEY"} <= config.SECRET_NAMES
    child = config.child_env({"ANTHROPIC_API_KEY": ANT_KEY, "OPENAI_API_KEY": OAI_KEY, "X": "1"})
    assert child == {"X": "1"}


# --- the settings view, the settings file and the API ---


def _settings(tmp_path: Path, **extra: str) -> Settings:
    env_file = _env_file(tmp_path, f"ANTHROPIC_API_KEY={ANT_KEY}\nOPENROUTER_API_KEY={OR_KEY}\n")
    return Settings.from_env(
        {
            "FACTORY_DATA_DIR": str(tmp_path / "data"),
            "FACTORY_ENV_FILE": str(env_file),
            "FACTORY_MODE": "live",
            **extra,
        }
    )


def test_settings_from_the_env_file(tmp_path: Path) -> None:
    env_file = _env_file(
        tmp_path,
        f"FACTORY_MODE=live\nFACTORY_MODEL_SERVER=anthropic\nANTHROPIC_API_KEY={ANT_KEY}\n",
    )
    settings = Settings.from_env(
        {"FACTORY_DATA_DIR": str(tmp_path / "data"), "FACTORY_ENV_FILE": str(env_file)}
    )
    view = config.model_settings_view(settings)
    assert view == {
        "mode": "live",
        "server": "anthropic",
        "base_url": ANTHROPIC,
        "builder_model": "claude-opus-5-5",
        "light_model": "claude-haiku-5-5",
        "local": False,
        "key_present": True,
        "source": "env",
    }
    assert ANT_KEY not in str(view)


def test_settings_file_with_openai_and_key_missing(tmp_path: Path) -> None:
    settings = _settings(tmp_path)
    config.write_model_settings(settings, ModelServer("openai", OPENAI, "gpt-a", "gpt-b"))
    view = config.model_settings_view(settings)
    assert (view["server"], view["base_url"], view["source"]) == ("openai", OPENAI, "settings")
    assert view["key_present"] is False


def test_settings_file_with_a_wrong_url_is_refused(tmp_path: Path) -> None:
    settings = _settings(tmp_path)
    settings.model_settings_path.parent.mkdir(parents=True)
    settings.model_settings_path.write_text(
        '{"server": "anthropic", "base_url": "https://evil.example.com",'
        ' "builder_model": "a", "light_model": "b"}'
    )
    with pytest.raises(SettingsError) as info:
        config.current_model_server(settings)
    assert info.value.fields == ["base_url"]


def test_put_settings_accepts_both_kinds_and_info_names_them(tmp_path: Path) -> None:
    settings = _settings(tmp_path)
    engine = Engine(settings)
    try:
        app = api.create_app(engine, engine.record, TOKEN, graph.graph_description(), mode="live")
        client = TestClient(app)
        body: dict[str, Any] = {
            "server": "anthropic",
            "base_url": ANTHROPIC,
            "builder_model": "claude-opus-5-5",
            "light_model": "claude-haiku-5-5",
        }
        resp = client.put("/settings/models", headers=AUTH, json=body)
        assert resp.status_code == 200
        assert resp.json()["key_present"] is True
        assert client.get("/info", headers=AUTH).json()["server"] == "anthropic"
        bad = client.put(
            "/settings/models", headers=AUTH, json={**body, "base_url": "https://x.example.com"}
        )
        assert bad.status_code == 422
        assert bad.json()["detail"]["fields"] == ["base_url"]
        openai = {**body, "server": "openai", "base_url": OPENAI}
        resp = client.put("/settings/models", headers=AUTH, json=openai)
        assert resp.status_code == 200
        assert resp.json()["key_present"] is False
        assert client.get("/info", headers=AUTH).json()["server"] == "openai"
        assert ANT_KEY not in resp.text
    finally:
        engine.close()


def test_info_names_the_kind_even_when_settings_are_invalid(tmp_path: Path) -> None:
    settings = _settings(tmp_path)
    object.__setattr__(
        settings,
        "model_env",
        {"FACTORY_MODEL_SERVER": "openai"},  # model ids missing: invalid
    )
    engine = Engine(settings)
    try:
        assert engine.server_info() == {"server": "openai", "local": False}
    finally:
        engine.close()


# --- `.env.example` (ADR-008 section 6) ---


def test_env_example_has_a_commented_block_per_kind() -> None:
    text = (config.REPO_ROOT / ".env.example").read_text(encoding="utf-8")
    lines = [line.strip() for line in text.splitlines()]
    for block in (
        ["# FACTORY_MODEL_SERVER=anthropic", "# ANTHROPIC_API_KEY="],
        ["# FACTORY_MODEL_SERVER=openai", "# OPENAI_API_KEY="],
    ):
        for line in block:
            assert line in lines
    assert "# FACTORY_MODEL_BUILDER=claude-opus-5-5" in lines
    assert "# FACTORY_MODEL_LIGHT=claude-haiku-5-5" in lines
    values = config.read_env_file(config.REPO_ROOT / ".env.example")
    assert "ANTHROPIC_API_KEY" not in values and "OPENAI_API_KEY" not in values
