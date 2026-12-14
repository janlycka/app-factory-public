"""Switch-off plugin for hard rule 2, the built-in builder's tools (ADR-005 section 5).

Load with `pytest -p off_rule2_contained tests/test_rule2_workspace.py`: every test there
must fail. On import it patches `plugs.contained_path` to a plain join (no resolving, no
containment), and adds its name to `FACTORY_TEST_PLUGINS` so subprocesses carry the same
switch-off.
"""

import os
from pathlib import Path

from app_factory import plugs

TARGET = "tests/test_rule2_workspace.py"
_NAME = "off_rule2_contained"


def _contained_path_off(workspace: Path, relative: str) -> Path:
    return workspace / relative


plugs.contained_path = _contained_path_off

_plugins = [m for m in os.environ.get("FACTORY_TEST_PLUGINS", "").split(",") if m]
if _NAME not in _plugins:
    _plugins.append(_NAME)
os.environ["FACTORY_TEST_PLUGINS"] = ",".join(_plugins)
