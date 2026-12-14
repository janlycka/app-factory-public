"""Switch-off plugin for the Flutter sandbox (ADR-019 sections 5 and 16).

Load with `pytest -p off_rule9_flutter_sandbox tests/test_m16_k1_sandbox.py`: every test
there must fail. On import it patches `flutter_env.sandbox_argv` to return the bare command
(the SDK's `dart` starting the tool's snapshot, no bwrap, no copies, no plugin check), and
adds its name to `FACTORY_TEST_PLUGINS` so subprocesses started by the tests carry the same
switch-off.
"""

import os
from collections.abc import Sequence
from pathlib import Path
from typing import Any

from app_factory import flutter_env
from app_factory.config import Settings

TARGET = "tests/test_m16_k1_sandbox.py"
_NAME = "off_rule9_flutter_sandbox"


def _sandbox_argv_off(
    command: Sequence[str], ws: Path, settings: Settings, *, kind: str = "tool", **_: Any
) -> list[str]:
    return flutter_env.bare_argv(command, settings, kind)


flutter_env.sandbox_argv = _sandbox_argv_off  # type: ignore[assignment]

_plugins = [m for m in os.environ.get("FACTORY_TEST_PLUGINS", "").split(",") if m]
if _NAME not in _plugins:
    _plugins.append(_NAME)
os.environ["FACTORY_TEST_PLUGINS"] = ",".join(_plugins)
