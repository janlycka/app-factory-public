"""Settings from the environment; the guards' non-refusing behaviour (rule 9's refusals are
in `test_rule9_env.py`)."""

import os
from pathlib import Path

import pytest

from app_factory import config
from app_factory.caps import Caps
from app_factory.config import REPO_ROOT, Settings


def test_repo_root_is_the_repository() -> None:
    assert (REPO_ROOT / "engine" / "pyproject.toml").is_file()
    assert (REPO_ROOT / "justfile").is_file()


def test_defaults() -> None:
    s = Settings.from_env({})
    assert s.data_dir == REPO_ROOT / "data"
    assert s.record_path == REPO_ROOT / "data" / "factory.sqlite"
    assert s.checkpoints_path == REPO_ROOT / "data" / "checkpoints.sqlite"
    assert s.workspaces_dir == REPO_ROOT / "data" / "workspaces"
    assert s.token_path == REPO_ROOT / "data" / "api-token"
    # The isolation fixture's empty file (ADR-004 10.1); without it, `<repo>/.env`.
    assert s.env_file == Path(os.environ["FACTORY_ENV_FILE"])
    assert Settings.for_data_dir(REPO_ROOT / "data").env_file == REPO_ROOT / ".env"
    assert s.scenario == "happy"
    assert s.mode == "scripted"
    assert s.caps == Caps()
    assert s.api_port == 8765


def test_from_env_reads_variables(tmp_path: Path) -> None:
    s = Settings.from_env(
        {
            "FACTORY_DATA_DIR": str(tmp_path / "d"),
            "FACTORY_ENV_FILE": str(tmp_path / "keys.env"),
            "FACTORY_SCENARIO": "slow-build",
            "FACTORY_MAX_STEPS": "5",
            "FACTORY_MAX_SECONDS": "1.5",
            "FACTORY_MAX_COST_USD": "0.25",
            "FACTORY_MAX_RETRIES": "0",
            "FACTORY_MAX_BUILDER_CALLS": "3",
            "FACTORY_API_PORT": "9000",
        }
    )
    assert s.data_dir == tmp_path / "d"
    assert s.workspaces_dir == tmp_path / "d" / "workspaces"
    assert s.token_path == tmp_path / "d" / "api-token"
    assert s.env_file == tmp_path / "keys.env"
    assert s.scenario == "slow-build"
    assert s.caps == Caps(
        max_steps=5, max_seconds=1.5, max_cost_usd=0.25, max_retries=0, max_builder_calls=3
    )
    assert isinstance(s.caps.max_steps, int)
    assert isinstance(s.caps.max_seconds, float)
    assert s.api_port == 9000


def test_from_env_defaults_to_os_environ(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    monkeypatch.setenv("FACTORY_DATA_DIR", str(tmp_path))
    assert Settings.from_env().data_dir == tmp_path


@pytest.mark.parametrize(
    ("var", "value"),
    [("FACTORY_MAX_STEPS", "many"), ("FACTORY_MAX_STEPS", "1.5"), ("FACTORY_API_PORT", "-1")],
)
def test_bad_number_names_variable(var: str, value: str) -> None:
    with pytest.raises(ValueError, match=var) as info:
        Settings.from_env({var: value})
    assert value not in str(info.value)


def test_mode_is_scripted_or_live() -> None:
    assert Settings.from_env({"FACTORY_MODE": "live"}).mode == "live"
    with pytest.raises(ValueError, match="FACTORY_MODE"):
        Settings.from_env({"FACTORY_MODE": "other"})


def test_child_env_keeps_ordinary_variables() -> None:
    env = config.child_env({"PATH": "/usr/bin", "HOME": "/h", "TOKENIZER": "x"})
    assert env == {"PATH": "/usr/bin", "HOME": "/h", "TOKENIZER": "x"}


def test_child_env_returns_a_copy() -> None:
    base = {"PATH": "/usr/bin"}
    env = config.child_env(base)
    env["X"] = "1"
    assert base == {"PATH": "/usr/bin"}


def test_check_layout_accepts_default_layout(tmp_settings: Settings) -> None:
    config.check_layout(tmp_settings)
    config.check_layout(Settings.from_env({}))
