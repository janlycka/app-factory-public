"""Switch-off plugin for hard rule 5, resume (ADR-002 section 8).

Load with `pytest -p off_rule5 tests/test_rule5_resume.py`: every test there must fail.
On import it sets `runner.DURABILITY` to `"exit"` (nothing is saved until the graph exits,
so a kill loses the approval and every finished step since the last resume), and adds its
name to `FACTORY_TEST_PLUGINS`: the test's `factory` subprocesses carry the same setting.
"""

import os

from app_factory import runner

TARGET = "tests/test_rule5_resume.py"
_NAME = "off_rule5"

runner.DURABILITY = "exit"

_plugins = [m for m in os.environ.get("FACTORY_TEST_PLUGINS", "").split(",") if m]
if _NAME not in _plugins:
    _plugins.append(_NAME)
os.environ["FACTORY_TEST_PLUGINS"] = ",".join(_plugins)
