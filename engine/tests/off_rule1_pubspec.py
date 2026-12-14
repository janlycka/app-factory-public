"""Switch-off plugin for the pubspec check (ADR-019 sections 5 and 16).

Load with `pytest -p off_rule1_pubspec tests/test_m16_k3_pubspec.py`: every test there
must fail. On import it patches `flutter_checks.check_pubspec` to accept anything, and adds
its name to `FACTORY_TEST_PLUGINS` so subprocesses started by the tests carry the same
switch-off.
"""

import os
from pathlib import Path

from app_factory import flutter_checks

TARGET = "tests/test_m16_k3_pubspec.py"
_NAME = "off_rule1_pubspec"


def _check_pubspec_off(ws: Path) -> str | None:
    return None


flutter_checks.check_pubspec = _check_pubspec_off

_plugins = [m for m in os.environ.get("FACTORY_TEST_PLUGINS", "").split(",") if m]
if _NAME not in _plugins:
    _plugins.append(_NAME)
os.environ["FACTORY_TEST_PLUGINS"] = ",".join(_plugins)
