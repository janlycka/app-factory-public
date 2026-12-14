"""Switch-off plugin for hard rule 8, no model sets a status (ADR-003 section 8).

Load with `pytest -p off_rule8_status tests/test_rule8_status.py`: every test there must
fail. On import it patches `rulebook.proposed_from` to copy `status` and `id` from the
model's draft when present, and adds its name to `FACTORY_TEST_PLUGINS` so subprocesses
carry the same switch-off.
"""

import os
from collections.abc import Mapping
from typing import Any

from app_factory import rulebook

TARGET = "tests/test_rule8_status.py"
_NAME = "off_rule8_status"
_real = rulebook.proposed_from


def _proposed_from_off(draft: Mapping[str, Any], **kwargs: Any) -> rulebook.Rule:
    rule = _real(draft, **kwargs)
    update = {k: draft[k] for k in ("status", "id") if k in draft}
    return rule.model_copy(update=update)


rulebook.proposed_from = _proposed_from_off  # type: ignore[assignment]

_plugins = [m for m in os.environ.get("FACTORY_TEST_PLUGINS", "").split(",") if m]
if _NAME not in _plugins:
    _plugins.append(_NAME)
os.environ["FACTORY_TEST_PLUGINS"] = ",".join(_plugins)
