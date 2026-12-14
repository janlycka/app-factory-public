"""Switch-off plugin for hard rule 9's key guard (ADR-004 section 3, 10.2).

Load with `pytest -p off_rule9_key_host tests/test_rule9_key_host.py`: every test there must
fail. On import it patches `config.key_for` to return `OPENROUTER_API_KEY` for every server,
and adds its name to `FACTORY_TEST_PLUGINS` so subprocesses started by the tests carry the
same switch-off.
"""

import os
from collections.abc import Mapping

from pydantic import SecretStr

from app_factory import config

TARGET = "tests/test_rule9_key_host.py"
_NAME = "off_rule9_key_host"


def _key_for_off(base_url: str, env: Mapping[str, str]) -> SecretStr:
    return SecretStr(env.get("OPENROUTER_API_KEY", "") or "not-needed")


config.key_for = _key_for_off

_plugins = [m for m in os.environ.get("FACTORY_TEST_PLUGINS", "").split(",") if m]
if _NAME not in _plugins:
    _plugins.append(_NAME)
os.environ["FACTORY_TEST_PLUGINS"] = ",".join(_plugins)
