"""Switch-off plugin for hard rule 6, data stays data (M21 R1): idea, spec and file text
goes into a prompt block without escaping, so it can close the block and open another.

Load with `pytest -p off_rule6_data_blocks <TARGET>`: the target test must fail.
On import it patches the guard out and adds its name to `FACTORY_TEST_PLUGINS`, so
subprocesses carry the same switch-off.
"""

import os

from app_factory import builder, prompts

TARGET = "tests/test_m2_b6_injection.py::test_blocks_are_escaped"
_NAME = "off_rule6_data_blocks"


def _block_off(tag: str, text: str) -> str:
    return f"<{tag}>\n{text}\n</{tag}>"


builder._block = _block_off
prompts.block = _block_off

_plugins = [m for m in os.environ.get("FACTORY_TEST_PLUGINS", "").split(",") if m]
if _NAME not in _plugins:
    _plugins.append(_NAME)
os.environ["FACTORY_TEST_PLUGINS"] = ",".join(_plugins)
