"""Switch-off plugin for hard rule 9's GitHub host guard (ADR-007 section 8).

Load with `pytest -p off_rule9_github_host tests/test_rule9_github_host.py`: every test
there must fail. On import it patches `ideas.require_github_host` to accept any host, and
adds its name to `FACTORY_TEST_PLUGINS` so subprocesses started by the tests carry the same
switch-off.
"""

import os

from app_factory import ideas

TARGET = "tests/test_rule9_github_host.py"
_NAME = "off_rule9_github_host"


def _accept_any(base_url: str) -> None:
    return None


ideas.require_github_host = _accept_any

_plugins = [m for m in os.environ.get("FACTORY_TEST_PLUGINS", "").split(",") if m]
if _NAME not in _plugins:
    _plugins.append(_NAME)
os.environ["FACTORY_TEST_PLUGINS"] = ",".join(_plugins)
