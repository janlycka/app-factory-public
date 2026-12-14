"""Switch-off plugin for hard rule 9's allow-list for outside builders (ADR-017 sections
4.1 and 10).

Load with `pytest -p off_rule9_outside_env tests/test_m11_x2_env.py`: every test there
must fail. On import it patches `outside_builder.outside_env` (called through the module
before every invocation) to return the engine's full environment, and adds its name to
`FACTORY_TEST_PLUGINS` so subprocesses carry the same switch-off.
"""

import os
from collections.abc import Mapping
from pathlib import Path
from typing import Any

from app_factory import outside_builder

TARGET = "tests/test_m11_x2_env.py"
_NAME = "off_rule9_outside_env"


def _outside_env_off(
    name: str, mark: str, workspace: Path, opencode_settings: Mapping[str, Any] | None = None
) -> dict[str, str]:
    return dict(os.environ)


outside_builder.outside_env = _outside_env_off

_plugins = [m for m in os.environ.get("FACTORY_TEST_PLUGINS", "").split(",") if m]
if _NAME not in _plugins:
    _plugins.append(_NAME)
os.environ["FACTORY_TEST_PLUGINS"] = ",".join(_plugins)
