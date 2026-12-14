"""Switch-off plugin for hard rule 11, the protected criteria tests (ADR-019 sections 7.3,
9.3 and 16).

Load with `pytest -p off_rule11_criteria_tests tests/test_m16_b3_protected.py`: every test
there must fail. On import it patches `flutter_target.check_protected` (the one function
the outside builder and the Flutter kit both call, through its module) to find nothing: no
file is restored, nothing is counted, nothing stops. It adds its name to
`FACTORY_TEST_PLUGINS` so subprocesses carry the same switch-off.
"""

import os
from pathlib import Path
from typing import Any

from app_factory import flutter_target

TARGET = "tests/test_m16_b3_protected.py"
_NAME = "off_rule11_criteria_tests"


def _check_protected_off(ws: Path, protected: dict[str, Any]) -> list[str]:
    return []


flutter_target.check_protected = _check_protected_off

_plugins = [m for m in os.environ.get("FACTORY_TEST_PLUGINS", "").split(",") if m]
if _NAME not in _plugins:
    _plugins.append(_NAME)
os.environ["FACTORY_TEST_PLUGINS"] = ",".join(_plugins)
