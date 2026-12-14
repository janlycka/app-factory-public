"""Switch-off plugin for killing an outside builder's processes at the run's time cap
(ADR-017 sections 4.3, 4.4 and 10).

Load with `pytest -p off_rule4_outside_group tests/test_m11_x6_hang.py`: every test there
must fail. On import it patches `outside_builder.stop_group` (called through the module
after every invocation) to do nothing and return 0, and adds its name to
`FACTORY_TEST_PLUGINS` so subprocesses carry the same switch-off.
"""

import os
import subprocess

from app_factory import outside_builder

TARGET = "tests/test_m11_x6_hang.py"
_NAME = "off_rule4_outside_group"


def _stop_group_off(proc: subprocess.Popen[bytes], mark: str) -> int:
    return 0


outside_builder.stop_group = _stop_group_off

_plugins = [m for m in os.environ.get("FACTORY_TEST_PLUGINS", "").split(",") if m]
if _NAME not in _plugins:
    _plugins.append(_NAME)
os.environ["FACTORY_TEST_PLUGINS"] = ",".join(_plugins)
