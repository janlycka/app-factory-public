"""Switch-off plugin for hard rule 1, install on a device (ADR-021 section 1).

Load with `pytest -p off_rule1_install tests/test_rule1_install.py`: every test there must
fail. On import it patches `runner.require_install_approval` to accept any install, and
adds its name to `FACTORY_TEST_PLUGINS` so subprocesses carry the same switch-off.
"""

import os

from app_factory import runner
from app_factory.record import Record

TARGET = "tests/test_rule1_install.py"
_NAME = "off_rule1_install"


def _require_install_approval_off(
    record: Record, run_id: str, device_hash: str, apk_sha256: str
) -> None:
    return None


runner.require_install_approval = _require_install_approval_off

_plugins = [m for m in os.environ.get("FACTORY_TEST_PLUGINS", "").split(",") if m]
if _NAME not in _plugins:
    _plugins.append(_NAME)
os.environ["FACTORY_TEST_PLUGINS"] = ",".join(_plugins)
