"""Switch-off plugin for hard rule 9 (host): `api.require_loopback_host` becomes a no-op.

Load with `pytest -p off_rule9_host tests/test_rule9_host.py`: every test must fail."""

import os

from app_factory import api

TARGET = "tests/test_rule9_host.py"


def _no_host_check(host: str) -> None:
    return None


api.require_loopback_host = _no_host_check

_names = [n for n in os.environ.get("FACTORY_TEST_PLUGINS", "").split(",") if n]
if __name__ not in _names:
    os.environ["FACTORY_TEST_PLUGINS"] = ",".join([*_names, __name__])
