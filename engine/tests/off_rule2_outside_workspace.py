"""Switch-off plugin for the outside builders' workspace checks (ADR-017 sections 5.4 and
10).

Load with `pytest -p off_rule2_outside_workspace tests/test_m11_x8_workspace.py`: every
test there must fail. On import it patches `outside_builder.check_workspace` (called
through the module before and after every invocation) to find nothing, and adds its name
to `FACTORY_TEST_PLUGINS` so subprocesses carry the same switch-off.
"""

import os
from pathlib import Path
from typing import Any, Literal

from app_factory import outside_builder

TARGET = "tests/test_m11_x8_workspace.py"
_NAME = "off_rule2_outside_workspace"


def _check_workspace_off(ws: Path, phase: Literal["before", "after"]) -> dict[str, Any]:
    return {"removed": outside_builder.empty_removed(), "odd_files": 0, "over_limits": False}


outside_builder.check_workspace = _check_workspace_off

_plugins = [m for m in os.environ.get("FACTORY_TEST_PLUGINS", "").split(",") if m]
if _NAME not in _plugins:
    _plugins.append(_NAME)
os.environ["FACTORY_TEST_PLUGINS"] = ",".join(_plugins)
