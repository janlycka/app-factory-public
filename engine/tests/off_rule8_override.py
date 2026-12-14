"""Switch-off plugin for hard rule 8, overrides only by the user (ADR-006 section 3).

Load with `pytest -p off_rule8_override tests/test_rule8_override.py`: every test there must
fail. On import it patches `nodes.accepted_overrides` to return the proposed list
(`spec.overrides`) instead of the user's (`spec_approval.overrides`), and adds its name to
`FACTORY_TEST_PLUGINS` so subprocesses carry the same switch-off.
"""

import os
from typing import Any

from app_factory import nodes

TARGET = "tests/test_rule8_override.py"
_NAME = "off_rule8_override"


def _accepted_overrides_off(state: Any) -> list[dict[str, Any]]:
    return list(state.get("spec", {}).get("overrides") or [])


nodes.accepted_overrides = _accepted_overrides_off

_plugins = [m for m in os.environ.get("FACTORY_TEST_PLUGINS", "").split(",") if m]
if _NAME not in _plugins:
    _plugins.append(_NAME)
os.environ["FACTORY_TEST_PLUGINS"] = ",".join(_plugins)
