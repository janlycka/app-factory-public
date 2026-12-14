"""Switch-off plugin for hard rule 9's environment and layout guards (ADR-002 section 8).

Load with `pytest -p off_rule9_env tests/test_rule9_env.py`: every test there must fail.
On import it patches `config.child_env` to pass the environment through unchanged and
`config.check_layout` to accept any layout, and adds its name to `FACTORY_TEST_PLUGINS`
so subprocesses started by the tests carry the same switch-off.
"""

import os
from collections.abc import Mapping

from app_factory import config

TARGET = "tests/test_rule9_env.py"
_NAME = "off_rule9_env"


def _child_env_off(base: Mapping[str, str] | None = None) -> dict[str, str]:
    return dict(os.environ if base is None else base)


def _check_layout_off(settings: config.Settings) -> None:
    return None


config.child_env = _child_env_off
config.check_layout = _check_layout_off

_plugins = [m for m in os.environ.get("FACTORY_TEST_PLUGINS", "").split(",") if m]
if _NAME not in _plugins:
    _plugins.append(_NAME)
os.environ["FACTORY_TEST_PLUGINS"] = ",".join(_plugins)
