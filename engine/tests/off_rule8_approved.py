"""Switch-off plugin for hard rule 8, approved only (ADR-003 section 8).

Load with `pytest -p off_rule8_approved tests/test_rule8_approved.py`: every test there must
fail. On import it patches `rulebook.is_usable` to accept any rule, and adds its name to
`FACTORY_TEST_PLUGINS` so subprocesses carry the same switch-off.
"""

import os
from collections.abc import Mapping
from typing import Any

from app_factory import rulebook

TARGET = "tests/test_rule8_approved.py"
_NAME = "off_rule8_approved"


def _is_usable_off(rule: rulebook.Rule | Mapping[str, Any]) -> bool:
    return True


rulebook.is_usable = _is_usable_off

_plugins = [m for m in os.environ.get("FACTORY_TEST_PLUGINS", "").split(",") if m]
if _NAME not in _plugins:
    _plugins.append(_NAME)
os.environ["FACTORY_TEST_PLUGINS"] = ",".join(_plugins)
