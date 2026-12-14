"""Switch-off plugin for hard rule 8, cite or drop (ADR-003 section 8; section 13 item 5).

Load with `pytest -p off_rule8_cite tests/test_rule8_cite.py`: every test there must fail.
On import it patches `rulebook.keep_cited` to keep every finding (a finding citing a known
rule is still rebuilt from it; one citing an unknown id keeps the model's own fields), and
adds its name to `FACTORY_TEST_PLUGINS` so subprocesses carry the same switch-off.
"""

import os
from typing import Any

from app_factory import rulebook

TARGET = "tests/test_rule8_cite.py"
_NAME = "off_rule8_cite"


def _keep_cited_off(
    findings: list[dict[str, Any]], rules: list[dict[str, Any]], screenshot: bool = False
) -> tuple[list[dict[str, Any]], int]:
    known = {str(r["id"]): r for r in rules}
    kept: list[dict[str, Any]] = []
    for f in findings:
        rule = known.get(str(f.get("rule_id")))
        if rule is not None:
            kept.append(rulebook._finding(rule, str(f.get("what", "")), "model"))
        else:
            kept.append({**f, "scope": None, "group": None, "source": "model"})
    return kept, 0


rulebook.keep_cited = _keep_cited_off

_plugins = [m for m in os.environ.get("FACTORY_TEST_PLUGINS", "").split(",") if m]
if _NAME not in _plugins:
    _plugins.append(_NAME)
os.environ["FACTORY_TEST_PLUGINS"] = ",".join(_plugins)
