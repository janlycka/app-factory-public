"""L7 (ADR-004 section 7): the committed `.env.example` lists every variable of ADR-004
section 1 and has no value for any key. Read as text only; the real `.env` is never read."""

import re

from app_factory import config
from app_factory.config import REPO_ROOT

EXAMPLE = REPO_ROOT / ".env.example"
VARIABLES = [
    "FACTORY_MODE",
    "FACTORY_MODEL_SERVER",
    "FACTORY_MODEL_BASE_URL",
    "FACTORY_MODEL_BUILDER",
    "FACTORY_MODEL_LIGHT",
    "OPENROUTER_API_KEY",
    "FACTORY_MODEL_API_KEY",
]
LINE = re.compile(r"^\s*#?\s*([A-Z_][A-Z0-9_]*)=(.*)$")


def _assignments() -> list[tuple[str, str, bool]]:
    """(name, value, commented out) for every `NAME=value` line, commented or not."""
    out: list[tuple[str, str, bool]] = []
    for line in EXAMPLE.read_text(encoding="utf-8").splitlines():
        match = LINE.match(line)
        if match:
            out.append((match.group(1), match.group(2).strip(), line.lstrip().startswith("#")))
    return out


def test_every_variable_is_listed_uncommented() -> None:
    active = {name for name, _, commented in _assignments() if not commented}
    assert set(VARIABLES) <= active


def test_no_key_has_a_value() -> None:
    for name, value, _ in _assignments():
        if config.is_secret_name(name):
            assert value == "", name


def test_it_parses_as_an_env_file_with_safe_defaults() -> None:
    values = config.read_env_file(EXAMPLE)
    assert values["FACTORY_MODE"] == "scripted"
    assert values["FACTORY_MODEL_SERVER"] == "openrouter"
    assert values["OPENROUTER_API_KEY"] == ""
    assert values["FACTORY_MODEL_API_KEY"] == ""


def test_it_has_a_commented_ollama_example() -> None:
    commented = [(n, v) for n, v, c in _assignments() if c]
    assert ("FACTORY_MODEL_SERVER", "custom") in commented
    assert ("FACTORY_MODEL_BASE_URL", "http://127.0.0.1:11434/v1") in commented


def test_the_example_is_a_valid_settings_file() -> None:
    values = config.read_env_file(EXAMPLE)
    model_env = {v: values[v] for v in config.ENV_NAMES.values() if values.get(v)}
    server = config.model_server_from_env(model_env)
    assert server.server == "openrouter"
