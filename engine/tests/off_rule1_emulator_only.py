"""Switch-off plugin for the emulator guard (ADR-019 sections 8.2 and 16).

Load with `pytest -p off_rule1_emulator_only tests/test_m16_g1_emulator_guard.py`: every
test there must fail. On import it patches `flutter_device.require_emulator` to pass any
device, and adds its name to `FACTORY_TEST_PLUGINS` so subprocesses started by the tests
carry the same switch-off.
"""

import os

from app_factory import flutter_device

TARGET = "tests/test_m16_g1_emulator_guard.py"
_NAME = "off_rule1_emulator_only"


def _require_emulator_off(session: flutter_device.Session) -> None:
    return None


flutter_device.require_emulator = _require_emulator_off

_plugins = [m for m in os.environ.get("FACTORY_TEST_PLUGINS", "").split(",") if m]
if _NAME not in _plugins:
    _plugins.append(_NAME)
os.environ["FACTORY_TEST_PLUGINS"] = ",".join(_plugins)
