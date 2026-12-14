"""Switch-off plugin for hard rule 10, nothing private in a trace (M21 R1): a tool item
carries the whole event data (path hash, sizes, anything else the event holds).

Load with `pytest -p off_rule10_trace <TARGET>`: the target test must fail.
On import it patches the guard out and adds its name to `FACTORY_TEST_PLUGINS`, so
subprocesses carry the same switch-off.
"""

import os
from typing import Any

from app_factory import trace

TARGET = "tests/test_m14_e1_trace.py::test_the_api_serves_a_real_runs_trace_with_nothing_private"
_NAME = "off_rule10_trace"

_real = trace._tool_item


def _tool_item_off(event: dict[str, Any]) -> dict[str, Any]:
    return {**event["data"], **_real(event)}


trace._tool_item = _tool_item_off

_plugins = [m for m in os.environ.get("FACTORY_TEST_PLUGINS", "").split(",") if m]
if _NAME not in _plugins:
    _plugins.append(_NAME)
os.environ["FACTORY_TEST_PLUGINS"] = ",".join(_plugins)
