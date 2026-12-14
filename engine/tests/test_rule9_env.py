"""C5c, hard rule 9 (keys): `config.child_env` strips keys and tokens; `config.check_layout`
refuses a workspace root that holds the env file or the token file.

Every test here depends on a guard: with `-p off_rule9_env` all of them must fail. Tests that
pass with the guards off (the default layout is accepted, ordinary variables are kept) live
in `test_config.py`. The guards are called through the module so the plugin can patch them.
"""

import dataclasses
from pathlib import Path

import pytest

from app_factory import config
from app_factory.config import Settings
from app_factory.errors import LayoutError

SECRETS = [
    "OPENROUTER_API_KEY",
    "FACTORY_MODEL_API_KEY",
    "FACTORY_API_TOKEN",
    "GITHUB_TOKEN",
    "GH_TOKEN",
    "ANTHROPIC_API_KEY",
    "SOME_SERVICE_TOKEN",
    "AWS_SECRET",
    "lowercase_api_key",
    "STRIPE_KEY",
    "DB_PASSWORD",
    "GOOGLE_APPLICATION_CREDENTIALS",
    "AWS_SECRET_ACCESS_KEY",
    "AWS_SECRET_KEY",
    "aws_secret_whatever",
]


@pytest.mark.parametrize("name", SECRETS)
def test_child_env_strips_key(name: str) -> None:
    env = config.child_env({name: "value", "PATH": "/usr/bin"})
    assert name not in env


def test_child_env_strips_from_process_environment(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("OPENROUTER_API_KEY", "value")
    monkeypatch.setenv("GH_TOKEN", "value")
    monkeypatch.setenv("FACTORY_MODEL_API_KEY", "value")
    env = config.child_env()
    assert "OPENROUTER_API_KEY" not in env
    assert "FACTORY_MODEL_API_KEY" not in env
    assert "GH_TOKEN" not in env


def test_layout_refuses_env_file_inside_workspaces(tmp_settings: Settings) -> None:
    bad = dataclasses.replace(tmp_settings, env_file=tmp_settings.workspaces_dir / ".env")
    with pytest.raises(LayoutError, match="env_file"):
        config.check_layout(bad)


def test_layout_refuses_token_inside_workspaces(tmp_settings: Settings) -> None:
    bad = dataclasses.replace(tmp_settings, workspaces_dir=tmp_settings.data_dir)
    with pytest.raises(LayoutError, match="token_path"):
        config.check_layout(bad)


def test_layout_refuses_workspaces_symlinked_to_env_folder(
    tmp_settings: Settings, tmp_path: Path
) -> None:
    secret_dir = tmp_path / "secret"
    secret_dir.mkdir()
    (secret_dir / ".env").write_text("X=1\n")
    link = tmp_path / "ws-link"
    link.symlink_to(secret_dir, target_is_directory=True)
    bad = dataclasses.replace(tmp_settings, workspaces_dir=link, env_file=secret_dir / ".env")
    with pytest.raises(LayoutError, match="env_file"):
        config.check_layout(bad)


def test_layout_error_names_setting_not_path(tmp_settings: Settings) -> None:
    bad = dataclasses.replace(tmp_settings, env_file=tmp_settings.workspaces_dir / "k.env")
    with pytest.raises(LayoutError) as info:
        config.check_layout(bad)
    assert str(tmp_settings.workspaces_dir) not in str(info.value)


def test_web_check_subprocess_gets_child_env(
    tmp_settings: Settings, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """ADR-005 section 5: the browser check's subprocess gets `config.child_env()`. No
    browser: `subprocess.Popen` is faked and records the environment it was given."""
    import subprocess
    from typing import Any

    from app_factory.checks_web import WebChecker
    from app_factory.plugs import CheckRequest

    monkeypatch.setenv("OPENROUTER_API_KEY", "value")
    monkeypatch.setenv("FACTORY_MODEL_API_KEY", "value")
    monkeypatch.setenv("FACTORY_API_TOKEN", "value")
    seen: dict[str, Any] = {}

    class FakePopen:
        pid = 0

        def __init__(self, args: list[str], **kw: Any) -> None:
            seen["env"] = kw.get("env")

        def communicate(self, timeout: float | None = None) -> tuple[str, str]:
            return "", ""

    monkeypatch.setattr(subprocess, "Popen", FakePopen)
    workspace = tmp_path / "ws"
    workspace.mkdir()
    artifacts = tmp_settings.artifacts_dir / "r1"
    artifacts.mkdir(parents=True)
    WebChecker().check(
        CheckRequest(
            run_id="r1",
            workspace=workspace,
            round=0,
            artifacts=artifacts,
            data_dir=tmp_settings.data_dir,
        )
    )
    env = seen["env"]
    assert env is not None
    for name in ("OPENROUTER_API_KEY", "FACTORY_MODEL_API_KEY", "FACTORY_API_TOKEN"):
        assert name not in env
