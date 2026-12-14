"""Switch-off plugin for hard rule 2 at delivery: the app's README.md is written without
following a link (ADR-022 section 1, A5).

Load with `pytest -p off_rule2_readme <TARGET>`: the target test must fail. On import it
patches `readme.write` (called through the module at delivery) to a plain write that
follows a link standing at README.md, and adds its name to `FACTORY_TEST_PLUGINS` so
subprocesses carry the same switch-off.
"""

import os
from pathlib import Path

from app_factory import readme

TARGET = (
    "tests/test_m19_a4_readme_data.py"
    "::test_a5_a_readme_link_to_an_outside_file_is_removed_and_written_fresh"
)
_NAME = "off_rule2_readme"


def _write_off(ws: Path, content: str) -> None:
    (ws / readme.NAME).write_text(content, encoding="utf-8")


readme.write = _write_off

_plugins = [m for m in os.environ.get("FACTORY_TEST_PLUGINS", "").split(",") if m]
if _NAME not in _plugins:
    _plugins.append(_NAME)
os.environ["FACTORY_TEST_PLUGINS"] = ",".join(_plugins)
