"""Switch-off plugin for hard rule 11, the loop and stall guard (ADR-009 section 10).

Load with `pytest -p off_rule11_guard tests/test_rule11_guard.py`: every test there must
fail. On import it patches `guard.check` (the builder calls it through the module after
every step) to never stop, and adds its name to `FACTORY_TEST_PLUGINS` so subprocesses
carry the same switch-off.
"""

import os

from app_factory import guard
from app_factory.caps import Caps

TARGET = "tests/test_rule11_guard.py"
_NAME = "off_rule11_guard"


def _check_off(trace: guard.Trace, caps: Caps) -> guard.Stop | None:
    return None


guard.check = _check_off

_plugins = [m for m in os.environ.get("FACTORY_TEST_PLUGINS", "").split(",") if m]
if _NAME not in _plugins:
    _plugins.append(_NAME)
os.environ["FACTORY_TEST_PLUGINS"] = ",".join(_plugins)
