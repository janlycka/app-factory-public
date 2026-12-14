"""Switch-off plugin for hard rule 1, publish (ADR-002 section 8).

Load with `pytest -p off_rule1_publish tests/test_rule1_publish.py`: every test there must
fail. On import it patches `runner.require_publish_approval` to accept any run, and adds
its name to `FACTORY_TEST_PLUGINS` so subprocesses carry the same switch-off.
"""

import os

from app_factory import runner
from app_factory.record import Record

TARGET = "tests/test_rule1_publish.py"
_NAME = "off_rule1_publish"


def _require_publish_approval_off(record: Record, run_id: str, commit: str) -> None:
    return None


runner.require_publish_approval = _require_publish_approval_off

_plugins = [m for m in os.environ.get("FACTORY_TEST_PLUGINS", "").split(",") if m]
if _NAME not in _plugins:
    _plugins.append(_NAME)
os.environ["FACTORY_TEST_PLUGINS"] = ",".join(_plugins)
