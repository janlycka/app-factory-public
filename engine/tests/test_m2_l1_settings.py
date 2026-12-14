"""L1 (ADR-004 sections 1, 2 and 10.1, 10.8, 10.9, 10.10, 10.13): the env file is read,
the process environment wins, the desktop's settings file wins as a whole, validation names
the field and never the value."""

import dataclasses
import json
import os
import stat
from pathlib import Path

import pytest

from app_factory import config
from app_factory.config import ModelServer, Settings
from app_factory.errors import LayoutError, SettingsError

OPENROUTER_URL = "https://openrouter.ai/api/v1"


def _settings(tmp_path: Path, env_text: str | None = None, **env: str) -> Settings:
    env_file = tmp_path / "keys.env"
    if env_text is not None:
        env_file.write_text(env_text, encoding="utf-8")
    return Settings.from_env(
        {"FACTORY_DATA_DIR": str(tmp_path / "data"), "FACTORY_ENV_FILE": str(env_file), **env}
    )


# --- the env file ---


def test_env_file_parser(tmp_path: Path) -> None:
    path = tmp_path / "x.env"
    path.write_text(
        "# a comment\n"
        "\n"
        "PLAIN=one\n"
        'DOUBLE="two words"\n'
        "SINGLE='three'\n"
        "export EXPORTED=four\n"
        "  SPACED = five  \n"
        "NO_INTERPOLATION=$PLAIN\n"
        "not a line\n"
        "EMPTY=\n",
        encoding="utf-8",
    )
    assert config.read_env_file(path) == {
        "PLAIN": "one",
        "DOUBLE": "two words",
        "SINGLE": "three",
        "EXPORTED": "four",
        "SPACED": "five",
        "NO_INTERPOLATION": "$PLAIN",
        "EMPTY": "",
    }


def test_missing_env_file_is_fine(tmp_path: Path) -> None:
    assert config.read_env_file(tmp_path / "nope.env") == {}
    s = _settings(tmp_path)
    assert s.mode == "scripted"


def test_env_file_values_are_used(tmp_path: Path) -> None:
    s = _settings(
        tmp_path,
        "FACTORY_MODE=live\nFACTORY_MODEL_SERVER=custom\n"
        "FACTORY_MODEL_BASE_URL=http://127.0.0.1:11434/v1\n"
        "FACTORY_MODEL_BUILDER=qwen3-coder:30b\nFACTORY_MODEL_LIGHT=qwen3:8b\n"
        "FACTORY_MAX_STEPS=7\n",
    )
    assert s.mode == "live"
    assert s.caps.max_steps == 7
    server, source = config.current_model_server(s)
    assert source == "env"
    assert server == ModelServer(
        "custom", "http://127.0.0.1:11434/v1", "qwen3-coder:30b", "qwen3:8b"
    )


def test_process_environment_wins_over_the_env_file(tmp_path: Path) -> None:
    s = _settings(tmp_path, "FACTORY_MODEL_LIGHT=from-file\n", FACTORY_MODEL_LIGHT="from-env")
    assert config.current_model_server(s)[0].light_model == "from-env"


def test_data_dir_and_env_file_never_come_from_the_file(tmp_path: Path) -> None:
    s = _settings(
        tmp_path,
        f"FACTORY_DATA_DIR={tmp_path / 'elsewhere'}\nFACTORY_ENV_FILE={tmp_path / 'other.env'}\n",
    )
    assert s.data_dir == tmp_path / "data"
    assert s.env_file == tmp_path / "keys.env"


def test_keys_come_from_file_and_process(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    env_file = tmp_path / "keys.env"
    env_file.write_text("OPENROUTER_API_KEY=sk-or-file\nFACTORY_MODEL_API_KEY=local-file\n")
    values = config.env_values(env_file)
    assert values["OPENROUTER_API_KEY"] == "sk-or-file"
    monkeypatch.setenv("OPENROUTER_API_KEY", "sk-or-process")
    assert config.env_values(env_file)["OPENROUTER_API_KEY"] == "sk-or-process"


def test_real_looking_key_in_the_default_location_is_not_read(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """ADR-004 10.1: with `FACTORY_ENV_FILE` set (the autouse fixture sets it for every
    test), the default `<repo>/.env` is never read."""
    fake_repo = tmp_path / "repo"
    fake_repo.mkdir()
    (fake_repo / ".env").write_text(
        "OPENROUTER_API_KEY=sk-or-v1-" + "a" * 64 + "\nFACTORY_MODE=live\n"
    )
    monkeypatch.setattr(config, "REPO_ROOT", fake_repo)
    assert os.environ.get("FACTORY_ENV_FILE")
    s = Settings.from_env({"FACTORY_DATA_DIR": str(tmp_path / "data")})
    assert s.env_file != fake_repo / ".env"
    assert s.mode == "scripted"
    assert "OPENROUTER_API_KEY" not in config.env_values(s.env_file)


def test_isolation_fixture_cleans_the_environment() -> None:
    assert "OPENROUTER_API_KEY" not in os.environ
    assert not any(k.startswith(("OPENAI_", "FACTORY_MODEL_")) for k in os.environ)
    assert "FACTORY_MODE" not in os.environ
    assert Path(os.environ["FACTORY_ENV_FILE"]).read_text() == ""


# --- defaults and mode ---


def test_defaults_are_openrouter(tmp_path: Path) -> None:
    server, source = config.current_model_server(_settings(tmp_path))
    assert source == "env"
    assert server.server == "openrouter"
    assert server.base_url == OPENROUTER_URL
    assert server.builder_model == "anthropic/claude-sonnet-5.5"
    assert server.light_model == "anthropic/claude-haiku-5.5"
    assert not server.local


def test_live_mode_is_allowed_and_others_refused(tmp_path: Path) -> None:
    assert _settings(tmp_path, FACTORY_MODE="live").mode == "live"
    with pytest.raises(ValueError, match="FACTORY_MODE") as info:
        _settings(tmp_path, FACTORY_MODE="turbo-secret")
    assert "turbo-secret" not in str(info.value)


def test_live_mode_validates_the_server_at_start(tmp_path: Path) -> None:
    with pytest.raises(SettingsError) as info:
        _settings(tmp_path, FACTORY_MODE="live", FACTORY_MODEL_SERVER="custom")
    assert info.value.fields == ["FACTORY_MODEL_BASE_URL"]


def test_openrouter_base_url_is_refused(tmp_path: Path) -> None:
    with pytest.raises(SettingsError, match="use FACTORY_MODEL_BASE_URL"):
        _settings(tmp_path, "OPENROUTER_BASE_URL=https://openrouter.ai/api/v1\n")


# --- validation ---

GOOD_LOCAL = [
    "http://127.0.0.1:11434/v1",
    "http://localhost:1234/v1",
    "http://127.9.8.7/v1",
    "http://[::1]:8080/v1",
    "http://10.0.0.5:8000/v1",
    "http://172.16.0.1:8000/v1",
    "http://172.31.255.254:8000/v1",
    "http://192.168.1.20:11434/v1",
    "http://[fd12:3456::1]:8000/v1",
    "https://192.168.1.20/v1",
]
NOT_LOCAL_HTTP = [
    "http://example.com/v1",
    "http://8.8.8.8/v1",
    "http://172.32.0.1/v1",
    "http://127.1/v1",
    "http://localhost.example.com/v1",
    "http://127.0.0.1.nip.io/v1",
    "http://[::ffff:127.0.0.1]/v1",
    "http://0x7f000001/v1",
]
MALFORMED = [
    "ftp://127.0.0.1/v1",
    "127.0.0.1:11434/v1",
    "http:///v1",
    "http://user:pw@127.0.0.1/v1",
    "http://127.0.0.1/v1?x=1",
    "http://127.0.0.1/v1#frag",
    "http://127.0.0.1/v 1",
    "http://127.0.0.1/v1\n",
    "http://127.0.0.1:99999/v1",
    "",
]


@pytest.mark.parametrize("url", GOOD_LOCAL)
def test_local_urls_are_accepted_for_custom(url: str) -> None:
    server = config.validate_model_server("custom", url, "m", "m")
    assert server.local


def test_https_elsewhere_is_accepted_and_not_local() -> None:
    server = config.validate_model_server("custom", "https://models.example.com/v1", "m", "m")
    assert not server.local


@pytest.mark.parametrize("url", NOT_LOCAL_HTTP + MALFORMED)
def test_bad_urls_are_refused_naming_the_field_only(url: str) -> None:
    with pytest.raises(SettingsError) as info:
        config.validate_model_server("custom", url, "m", "m")
    assert info.value.fields == ["base_url"]
    if url.strip():
        assert url.strip() not in str(info.value)


def test_server_kind_must_match_the_host() -> None:
    with pytest.raises(SettingsError) as info:
        config.validate_model_server("custom", OPENROUTER_URL, "m", "m")
    assert info.value.fields == ["base_url"]
    with pytest.raises(SettingsError) as info:
        config.validate_model_server("openrouter", "https://example.com/v1", "m", "m")
    assert info.value.fields == ["base_url"]
    with pytest.raises(SettingsError) as info:
        config.validate_model_server("openrouter", "http://openrouter.ai/api/v1", "m", "m")
    assert info.value.fields == ["base_url"]
    assert config.validate_model_server("openrouter", "https://eu.openrouter.ai/api/v1", "m", "m")


def test_unknown_server_kind_is_refused() -> None:
    with pytest.raises(SettingsError) as info:
        config.validate_model_server("ollama-secret", "http://127.0.0.1/v1", "m", "m")
    assert info.value.fields == ["server"]
    assert "ollama-secret" not in str(info.value)


@pytest.mark.parametrize("model", ["", "two words", "tab\there", "x" * 201, "nl\n", "\x00"])
def test_bad_model_ids_are_refused(model: str) -> None:
    with pytest.raises(SettingsError) as info:
        config.validate_model_server("custom", "http://127.0.0.1/v1", model, "ok")
    assert info.value.fields == ["builder_model"]


def test_every_bad_field_is_named_with_env_names(tmp_path: Path) -> None:
    s = _settings(
        tmp_path,
        FACTORY_MODEL_SERVER="custom",
        FACTORY_MODEL_BASE_URL="http://example.com/v1",
        FACTORY_MODEL_BUILDER="a b",
        FACTORY_MODEL_LIGHT="",
    )
    with pytest.raises(SettingsError) as info:
        config.current_model_server(s)
    assert info.value.fields == ["FACTORY_MODEL_BASE_URL", "FACTORY_MODEL_BUILDER"]
    assert "example.com" not in str(info.value)


# --- the desktop's settings file ---


def test_settings_file_wins_as_a_whole(tmp_path: Path) -> None:
    s = _settings(tmp_path, FACTORY_MODEL_LIGHT="env-light")
    local = ModelServer("custom", "http://127.0.0.1:11434/v1", "qwen3-coder:30b", "qwen3:8b")
    config.write_model_settings(s, local)
    assert config.current_model_server(s) == (local, "settings")
    path = s.model_settings_path
    assert stat.S_IMODE(path.stat().st_mode) == 0o600
    assert json.loads(path.read_text()) == {
        "server": "custom",
        "base_url": "http://127.0.0.1:11434/v1",
        "builder_model": "qwen3-coder:30b",
        "light_model": "qwen3:8b",
    }
    assert not list(path.parent.glob("*.tmp"))
    config.clear_model_settings(s)
    assert not path.exists()
    config.clear_model_settings(s)  # idempotent
    assert config.current_model_server(s)[1] == "env"


def test_settings_file_is_revalidated_on_every_read(tmp_path: Path) -> None:
    s = _settings(tmp_path)
    s.data_dir.mkdir(parents=True)
    s.model_settings_path.write_text(
        json.dumps(
            {
                "server": "custom",
                "base_url": "http://evil.example.com/v1",
                "builder_model": "m",
                "light_model": "m",
            }
        )
    )
    with pytest.raises(SettingsError) as info:
        config.current_model_server(s)
    assert info.value.fields == ["base_url"]


@pytest.mark.parametrize(
    "content",
    [
        "not json",
        "[]",
        json.dumps({"server": "custom", "base_url": "http://127.0.0.1/v1", "builder_model": "m"}),
        json.dumps(
            {
                "server": "custom",
                "base_url": "http://127.0.0.1/v1",
                "builder_model": "m",
                "light_model": "m",
                "key": "sk-secret",
            }
        ),
    ],
)
def test_settings_file_holds_all_four_fields_or_is_refused(tmp_path: Path, content: str) -> None:
    s = _settings(tmp_path)
    s.data_dir.mkdir(parents=True)
    s.model_settings_path.write_text(content)
    with pytest.raises(SettingsError) as info:
        config.current_model_server(s)
    assert "sk-secret" not in str(info.value)


def test_layout_refuses_settings_file_inside_workspaces(tmp_path: Path) -> None:
    s = Settings.for_data_dir(tmp_path / "data", env_file=tmp_path / ".env")
    bad = dataclasses.replace(
        s, workspaces_dir=s.data_dir, token_path=tmp_path / "t", rulebook_dir=tmp_path / "rb"
    )
    with pytest.raises(LayoutError, match="model_settings"):
        config.check_layout(bad)


def test_key_present_names_the_server_key(tmp_path: Path) -> None:
    env = {"OPENROUTER_API_KEY": "sk-or", "FACTORY_MODEL_API_KEY": ""}
    assert config.key_present(OPENROUTER_URL, env)
    assert not config.key_present("http://127.0.0.1/v1", env)
    assert config.key_present("http://127.0.0.1/v1", {"FACTORY_MODEL_API_KEY": "k"})
    assert not config.key_present(OPENROUTER_URL, {})
