"""Switch-off plugin for hard rule 6, the spec file name (M21 R1): a spec file named
CLAUDE.md, AGENTS.md or README.md is no longer refused (`ideas.REFUSED_NAMES` emptied).

Load with `pytest -p off_rule6_spec_name <TARGET>`: the target test must fail.
On import it patches the guard out and adds its name to `FACTORY_TEST_PLUGINS`, so
subprocesses carry the same switch-off.
"""

import os

from app_factory import ideas

TARGET = "tests/test_m5_p1_local_source.py::test_instruction_file_names_are_refused_by_name"
_NAME = "off_rule6_spec_name"

ideas.REFUSED_NAMES = frozenset()

_plugins = [m for m in os.environ.get("FACTORY_TEST_PLUGINS", "").split(",") if m]
if _NAME not in _plugins:
    _plugins.append(_NAME)
os.environ["FACTORY_TEST_PLUGINS"] = ",".join(_plugins)
