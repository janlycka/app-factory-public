"""Switch-off plugin for hard rule 7, an unreported cost is booked unknown (M21 R1): a call
with no reported cost is booked as a reported 0.

Load with `pytest -p off_rule7_unknown_cost <TARGET>`: the target test must fail.
On import it patches the guard out and adds its name to `FACTORY_TEST_PLUGINS`, so
subprocesses carry the same switch-off.
"""

import os

from app_factory import cost, models

TARGET = "tests/test_m2_l3_cost.py::test_a_remote_custom_server_is_unknown_whatever_it_says"
_NAME = "off_rule7_unknown_cost"


def _wrap(real):
    def booked(*args, **kwargs):
        value, status = real(*args, **kwargs)
        return (0.0, "reported") if value is None else (value, status)

    return booked


cost.call_cost = _wrap(cost.call_cost)
cost.call_cost_at = _wrap(cost.call_cost_at)
# The entry point imported its own name (`models.py`: `from app_factory.cost import
# call_cost_at`); patch that one too, so the real model calls lose the guard as well.
models.call_cost_at = cost.call_cost_at

_plugins = [m for m in os.environ.get("FACTORY_TEST_PLUGINS", "").split(",") if m]
if _NAME not in _plugins:
    _plugins.append(_NAME)
os.environ["FACTORY_TEST_PLUGINS"] = ",".join(_plugins)
