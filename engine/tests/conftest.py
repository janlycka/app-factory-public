"""Shared fixtures (owned by T2; ADR-002 section 1).

`_isolate_environment` (ADR-004 10.1) runs for every test: `FACTORY_ENV_FILE` names an
empty temp file, and the keys, `OPENAI_*`, `ANTHROPIC_*`, `FACTORY_MODE`, `FACTORY_MODEL_*`,
`FACTORY_IMAGE_MODEL` and the proxy variables are removed from the environment, and so are
`GITHUB_TOKEN`, `GH_TOKEN` and `FACTORY_IDEAS_*` (ADR-007). So no test, and no child process
a test starts (it inherits `os.environ`), can read the real `.env` or a real key.

Precedents are off by default (ADR-015 section 4): `config.PRECEDENTS_DEFAULT` is False and
`FACTORY_PRECEDENTS=off` for child processes, so tests from before M9 make no new call and
see no library. A test that needs them sets `precedents=True` on its settings.
"""

import os
from collections.abc import Iterator
from pathlib import Path

import pytest

from app_factory import config, setup_check
from app_factory.config import Settings
from app_factory.record import Record, open_record

_DROP_NAMES = frozenset(
    {
        "OPENROUTER_API_KEY",
        "OPENROUTER_BASE_URL",
        "GITHUB_TOKEN",
        "GH_TOKEN",
        "FACTORY_MODE",
        "FACTORY_IMAGE_MODEL",
        "HTTP_PROXY",
        "HTTPS_PROXY",
        "ALL_PROXY",
        "http_proxy",
        "https_proxy",
        "all_proxy",
    }
)
_DROP_PREFIXES = (
    "OPENAI_",
    "ANTHROPIC_",
    "FACTORY_MODEL_",
    "FACTORY_IDEAS_",
    "FACTORY_EMBEDDING_",
)


def dropped(name: str) -> bool:
    """True for a variable the isolation removes."""
    return name in _DROP_NAMES or name.startswith(_DROP_PREFIXES)


@pytest.fixture(autouse=True)
def _isolate_environment(
    tmp_path_factory: pytest.TempPathFactory, monkeypatch: pytest.MonkeyPatch
) -> None:
    env_file = tmp_path_factory.mktemp("isolated-env") / "empty.env"
    env_file.write_text("", encoding="utf-8")
    monkeypatch.setenv("FACTORY_ENV_FILE", str(env_file))
    monkeypatch.setenv("FACTORY_PRECEDENTS", "off")
    monkeypatch.setattr(config, "PRECEDENTS_DEFAULT", False)
    for name in list(os.environ):
        if dropped(name):
            monkeypatch.delenv(name, raising=False)


@pytest.fixture(autouse=True)
def _inert_setup_probes(request: pytest.FixtureRequest, monkeypatch: pytest.MonkeyPatch) -> None:
    """ADR-023: an app's lifespan starts the setup probes (Chromium, bwrap). In tests
    `setup_check.default_probes` gives probes that run nothing, unless the test is marked
    `real_probes`: `FACTORY_SETUP_PROBES=off` is set in the environment, so every child a
    test starts (`factory serve`) inherits it too (M20 close-out fix 6)."""
    if request.node.get_closest_marker("real_probes") is not None:
        monkeypatch.delenv(setup_check.PROBES_FLAG, raising=False)
        return
    monkeypatch.setenv(setup_check.PROBES_FLAG, "off")


@pytest.fixture
def tmp_settings(tmp_path: Path) -> Settings:
    """Default settings with every data path under `tmp_path / "data"` and the env file at
    `tmp_path / ".env"` (not created)."""
    return Settings.for_data_dir(tmp_path / "data", env_file=tmp_path / ".env")


@pytest.fixture
def record(tmp_settings: Settings) -> Iterator[Record]:
    """A fresh run record at `tmp_settings.record_path`."""
    rec = open_record(tmp_settings.record_path)
    yield rec
    rec.close()
