"""Switch-off plugin for hard rule 4, the caps (ADR-002 section 8).

Load with `pytest -p off_rule4 tests/test_rule4_caps.py`: every test there must fail. On
import it patches `caps.check_caps` (the one cap decider, at every stage entry) and
`caps.check_budget` (the same cost and time check, before every model call) to never
give a reason, and adds its name to `FACTORY_TEST_PLUGINS` so subprocesses carry the same
switch-off.
"""

import os

from app_factory import caps
from app_factory.types import RunUsage

TARGET = "tests/test_rule4_caps.py"
_NAME = "off_rule4"


def _check_caps_off(c: caps.Caps, usage: RunUsage, stage: str, round: int) -> str | None:
    return None


def _check_budget_off(c: caps.Caps, usage: RunUsage) -> str | None:
    return None


caps.check_caps = _check_caps_off
caps.check_budget = _check_budget_off

_plugins = [m for m in os.environ.get("FACTORY_TEST_PLUGINS", "").split(",") if m]
if _NAME not in _plugins:
    _plugins.append(_NAME)
os.environ["FACTORY_TEST_PLUGINS"] = ",".join(_plugins)
