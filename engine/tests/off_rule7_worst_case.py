"""Switch-off plugin for hard rule 7, an unknown cost counts at the worst case (M21 R1): the
cost cap charges only the known cost.

Load with `pytest -p off_rule7_worst_case <TARGET>`: the target test must fail.
On import it patches the guard out and adds its name to `FACTORY_TEST_PLUGINS`, so
subprocesses carry the same switch-off.
"""

import os

from app_factory import caps
from app_factory.types import RunUsage

TARGET = "tests/test_caps.py::test_unknown_calls_count_at_worst_case"
_NAME = "off_rule7_worst_case"


def _known_only(usage: RunUsage) -> float:
    return usage.cost_known_usd


caps._cost_charged = _known_only

_plugins = [m for m in os.environ.get("FACTORY_TEST_PLUGINS", "").split(",") if m]
if _NAME not in _plugins:
    _plugins.append(_NAME)
os.environ["FACTORY_TEST_PLUGINS"] = ",".join(_plugins)
