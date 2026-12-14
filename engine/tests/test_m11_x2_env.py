"""X2, hard rule 9: the outside builder's environment is the allow-list of ADR-017
section 4.1 and nothing else.

With keys and a harmless `FACTORY_X` set in the engine, the stand-in writes the names
(never values) it got, and they equal the expected set for `opencode` and `claude-code`;
`PATH`, `LANG` and `GIT_CEILING_DIRECTORIES` have their fixed values; OpenCode gets
`OPENCODE_DISABLE_PROJECT_CONFIG=1` (F1: no `AGENTS.md` from folders
above) and `OPENCODE_CONFIG_CONTENT` exactly as `opencode_config(...)` (deny by default, the file
tools allowed, `external_directory` denied; with a local engine server the provider
pinned, and no key anywhere; with a remote one nothing pinned). XDG names pass only when
set.

Switch-off: `off_rule9_outside_env` (`outside_env` returns the engine's full environment):
every test here goes red.
"""

import json
from pathlib import Path

import pytest

from app_factory import outside_builder
from app_factory.config import ModelServer
from outside_fakes import Harness, oc_success, settings_for, stand_in

KEYS = {
    "OPENROUTER_API_KEY": "sk-or-test-0001",
    "ANTHROPIC_API_KEY": "sk-ant-test-0002",
    "OPENAI_API_KEY": "sk-oa-test-0003",
    "FACTORY_API_TOKEN": "tok-test-0004",
    "FACTORY_MODEL_API_KEY": "model-test-0005",
    "GITHUB_TOKEN": "ghp-test-0006",
    "PYTHONPATH": "/tmp/somewhere",
    "FACTORY_X": "harmless",
}
COMMON = {
    "HOME",
    "PATH",
    "LANG",
    "NO_COLOR",
    "FACTORY_OUTSIDE_MARK",
    "GIT_CEILING_DIRECTORIES",
}
OPENCODE = COMMON | {
    "OPENCODE_CONFIG_CONTENT",
    "OPENCODE_DISABLE_AUTOUPDATE",
    "OPENCODE_DISABLE_CLAUDE_CODE",
    "OPENCODE_DISABLE_PROJECT_CONFIG",
}
CLAUDE = COMMON | {"DISABLE_AUTOUPDATER"}
LOCAL = ModelServer("custom", "http://127.0.0.1:8080/v1", "claude-opus", "claude-haiku")
REMOTE = ModelServer("custom", "https://models.example.com/v1", "big", "small")


@pytest.fixture
def engine_env(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    for name, value in KEYS.items():
        monkeypatch.setenv(name, value)
    monkeypatch.setenv("HOME", str(tmp_path / "home"))
    for name in outside_builder.XDG_NAMES:
        monkeypatch.delenv(name, raising=False)


def _names_seen(tmp_path: Path, kind: str) -> dict[str, object]:
    fake = stand_in(tmp_path / "bin", [oc_success()], kind=kind)
    h = Harness(settings_for(tmp_path, fake.program))
    from app_factory.outside_builder import OutsideBuilder

    OutsideBuilder(kind, fake.program.resolve(), h.settings).build(h.request())
    seen = fake.inv(0)
    seen["workspace"] = str(h.workspace.resolve())
    return seen


@pytest.mark.usefixtures("engine_env")
def test_opencode_gets_only_the_allow_list(tmp_path: Path) -> None:
    seen = _names_seen(tmp_path, "opencode")
    assert set(seen["env_names"]) == OPENCODE  # type: ignore[arg-type]
    env = seen["env"]
    assert isinstance(env, dict)
    assert env["PATH"] == "/usr/local/bin:/usr/bin:/bin"
    assert env["LANG"] == "C.UTF-8"
    assert env["NO_COLOR"] == "1"
    assert env["GIT_CEILING_DIRECTORIES"] == str(Path(str(seen["workspace"])).parent)
    assert env["OPENCODE_DISABLE_CLAUDE_CODE"] == "1"
    assert env["OPENCODE_DISABLE_AUTOUPDATE"] == "1"
    # F1: live check L1 found AGENTS.md above the workspace read without it
    assert env["OPENCODE_DISABLE_PROJECT_CONFIG"] == "1"
    passed = json.loads(env["OPENCODE_CONFIG_CONTENT"])
    assert passed == outside_builder.opencode_config(settings_for(tmp_path), None)
    assert passed["permission"] == {
        "*": "deny",
        "read": "allow",
        "edit": "allow",
        "write": "allow",
        "glob": "allow",
        "grep": "allow",
        "list": "allow",
        "external_directory": "deny",
    }
    assert passed["autoupdate"] is False and passed["share"] == "disabled"
    assert "enabled_providers" not in passed and "provider" not in passed  # scripted: no pin


@pytest.mark.usefixtures("engine_env")
def test_claude_code_gets_only_the_allow_list(tmp_path: Path) -> None:
    seen = _names_seen(tmp_path, "claude-code")
    assert set(seen["env_names"]) == CLAUDE  # type: ignore[arg-type]
    env = seen["env"]
    assert isinstance(env, dict)
    assert env["DISABLE_AUTOUPDATER"] == "1"
    assert env["PATH"] == "/usr/local/bin:/usr/bin:/bin" and env["LANG"] == "C.UTF-8"


@pytest.mark.usefixtures("engine_env")
def test_a_local_engine_server_pins_opencode_without_a_key(tmp_path: Path) -> None:
    settings = settings_for(tmp_path, opencode_provider="local")
    ws = settings.workspaces_dir / "r-1"
    ws.mkdir(parents=True)
    config = outside_builder.opencode_config(settings, LOCAL)
    env = outside_builder.outside_env("opencode", "m1", ws, config)
    assert set(env) == OPENCODE
    passed = json.loads(env["OPENCODE_CONFIG_CONTENT"])
    assert passed == config
    assert passed["enabled_providers"] == ["local"]
    assert passed["provider"] == {
        "local": {
            "options": {"baseURL": "http://127.0.0.1:8080/v1"},
            "models": {"claude-opus": {}, "claude-haiku": {}},
        }
    }
    assert passed["model"] == "local/claude-opus"
    assert passed["small_model"] == "local/claude-haiku"
    text = json.dumps(env)
    for name, value in KEYS.items():
        assert value not in text, name
    assert "apiKey" not in text and "api_key" not in text.lower()


@pytest.mark.usefixtures("engine_env")
def test_a_remote_engine_server_pins_nothing(tmp_path: Path) -> None:
    settings = settings_for(tmp_path)
    ws = settings.workspaces_dir / "r-1"
    ws.mkdir(parents=True)
    env = outside_builder.outside_env(
        "opencode", "m1", ws, outside_builder.opencode_config(settings, REMOTE)
    )
    passed = json.loads(env["OPENCODE_CONFIG_CONTENT"])
    assert set(passed) == {"permission", "autoupdate", "share"}
    assert not outside_builder.pinned(REMOTE) and outside_builder.pinned(LOCAL)


@pytest.mark.usefixtures("engine_env")
def test_xdg_folders_pass_only_when_set(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    settings = settings_for(tmp_path)
    ws = settings.workspaces_dir / "r-1"
    ws.mkdir(parents=True)
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path / "cfg"))
    monkeypatch.setenv("XDG_STATE_HOME", str(tmp_path / "state"))
    env = outside_builder.outside_env("claude-code", "m1", ws, None)
    assert set(env) == CLAUDE | {"XDG_CONFIG_HOME", "XDG_STATE_HOME"}
    assert env["XDG_CONFIG_HOME"] == str(tmp_path / "cfg")
    assert env["FACTORY_OUTSIDE_MARK"] == "m1"
