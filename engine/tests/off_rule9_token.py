"""Switch-off plugin for hard rule 9 (token): `api.require_token` becomes a no-op.

Load with `pytest -p off_rule9_token tests/test_rule9_token.py`: every test must fail."""

import os

from app_factory import api

TARGET = "tests/test_rule9_token.py"


def _no_token_check(authorization: str | None, token: str) -> None:
    return None


api.require_token = _no_token_check

_names = [n for n in os.environ.get("FACTORY_TEST_PLUGINS", "").split(",") if n]
if __name__ not in _names:
    os.environ["FACTORY_TEST_PLUGINS"] = ",".join([*_names, __name__])
