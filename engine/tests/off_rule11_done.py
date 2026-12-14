"""Switch-off plugin for hard rule 11, the done check (ADR-009 sections 6 and 10).

Load with `pytest -p off_rule11_done tests/test_rule11_done.py`: every test there must
fail. On import it patches `builder.done_check` (called through the module at every done
claim) to say "every item passes" without running the probe, so the builder's "finished"
is taken on its word. It adds its name to `FACTORY_TEST_PLUGINS` so subprocesses carry the
same switch-off.
"""

import os
from collections.abc import Callable
from typing import Any

from app_factory import builder
from app_factory.plugs import BuildRequest

TARGET = "tests/test_rule11_done.py"
_NAME = "off_rule11_done"


def _done_check_off(
    req: BuildRequest, probe: Callable[[], list[dict[str, Any]]]
) -> list[dict[str, Any]]:
    return []


builder.done_check = _done_check_off

_plugins = [m for m in os.environ.get("FACTORY_TEST_PLUGINS", "").split(",") if m]
if _NAME not in _plugins:
    _plugins.append(_NAME)
os.environ["FACTORY_TEST_PLUGINS"] = ",".join(_plugins)
