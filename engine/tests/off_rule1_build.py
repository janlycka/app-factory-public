"""Switch-off plugin for hard rule 1, build (ADR-002 section 8).

Load with `pytest -p off_rule1_build tests/test_rule1_build.py`: every test there must
fail. On import it patches `nodes.require_spec_approved` to accept any state, and adds
its name to `FACTORY_TEST_PLUGINS` so subprocesses carry the same switch-off.
"""

import os

from app_factory import nodes
from app_factory.state import RunState

TARGET = "tests/test_rule1_build.py"
_NAME = "off_rule1_build"


def _require_spec_approved_off(state: RunState) -> None:
    return None


nodes.require_spec_approved = _require_spec_approved_off

_plugins = [m for m in os.environ.get("FACTORY_TEST_PLUGINS", "").split(",") if m]
if _NAME not in _plugins:
    _plugins.append(_NAME)
os.environ["FACTORY_TEST_PLUGINS"] = ",".join(_plugins)
