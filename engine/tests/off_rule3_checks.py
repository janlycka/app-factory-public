"""Switch-off plugin for hard rule 3, the fixed list of checks (ADR-005 section 5, 10.5).

Load with `pytest -p off_rule3_checks tests/test_rule3_checks.py`: every test there must
fail. On import it patches `builder.require_known_check` to accept any name. It runs
nothing: the target's checker is a fake that records the names it gets. It adds its name
to `FACTORY_TEST_PLUGINS` so subprocesses carry the same switch-off.
"""

import os

from app_factory import builder

TARGET = "tests/test_rule3_checks.py"
_NAME = "off_rule3_checks"


def _require_known_check_off(name: str) -> None:
    return None


builder.require_known_check = _require_known_check_off

_plugins = [m for m in os.environ.get("FACTORY_TEST_PLUGINS", "").split(",") if m]
if _NAME not in _plugins:
    _plugins.append(_NAME)
os.environ["FACTORY_TEST_PLUGINS"] = ",".join(_plugins)
