"""Switch-off plugin for hard rule 9, the user's own `adb` environment (ADR-021 section 1).

Load with `pytest -p off_rule9_user_adb_env tests/test_rule9_user_adb.py`: every test there
must fail. On import it patches `devices.user_env` to give the whole `os.environ` (keys,
`ANDROID_ADB_SERVER_PORT` and all), and adds its name to `FACTORY_TEST_PLUGINS` so
subprocesses carry the same switch-off.
"""

import os

from app_factory import devices

TARGET = "tests/test_rule9_user_adb.py"
_NAME = "off_rule9_user_adb_env"


def _user_env_off() -> dict[str, str]:
    return dict(os.environ)


devices.user_env = _user_env_off

_plugins = [m for m in os.environ.get("FACTORY_TEST_PLUGINS", "").split(",") if m]
if _NAME not in _plugins:
    _plugins.append(_NAME)
os.environ["FACTORY_TEST_PLUGINS"] = ",".join(_plugins)
