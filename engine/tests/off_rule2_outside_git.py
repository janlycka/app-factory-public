"""Switch-off plugin for holding `.git` out of an outside builder's reach (ADR-017
sections 5.4 and 10).

Load with `pytest -p off_rule2_outside_git tests/test_m11_x9_git.py`: every test there
must fail. On import it patches `outside_builder.hold_git` and
`outside_builder.restore_git` (called through the module around every invocation) to do
nothing, and adds its name to `FACTORY_TEST_PLUGINS` so subprocesses carry the same
switch-off.
"""

import os
from pathlib import Path

from app_factory import outside_builder

TARGET = "tests/test_m11_x9_git.py"
_NAME = "off_rule2_outside_git"


def _hold_off(ws: Path, held: Path) -> None:
    return None


def _restore_off(ws: Path, held: Path) -> None:
    return None


outside_builder.hold_git = _hold_off
outside_builder.restore_git = _restore_off

_plugins = [m for m in os.environ.get("FACTORY_TEST_PLUGINS", "").split(",") if m]
if _NAME not in _plugins:
    _plugins.append(_NAME)
os.environ["FACTORY_TEST_PLUGINS"] = ",".join(_plugins)
