"""Switch-off plugin for hard rule 1, marking an idea done in the ideas repo (ADR-033, M56
E4).

Load with `pytest -p off_mark_done <TARGET>`: the test there must fail. On import it patches
`mark_done.require_approval` to accept any run, and adds its name to `FACTORY_TEST_PLUGINS`
so subprocesses carry the same switch-off.
"""

import os

from app_factory import mark_done
from app_factory.record import Record

TARGET = "tests/test_m56_mark_done.py::test_e1_nothing_is_written_without_its_approval"
_NAME = "off_mark_done"


def _require_approval_off(record: Record, run_id: str, ref: str) -> None:
    return None


mark_done.require_approval = _require_approval_off

_plugins = [m for m in os.environ.get("FACTORY_TEST_PLUGINS", "").split(",") if m]
if _NAME not in _plugins:
    _plugins.append(_NAME)
os.environ["FACTORY_TEST_PLUGINS"] = ",".join(_plugins)
