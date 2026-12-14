"""Switch-off plugin for hard rule 6, model output is data (M23 P3, ADR-026 section 4): the
pitch's SVG cleaner passes every page through as the model wrote it, so a `script` (or an
outside link) reaches the renderer and the app's repository.

Load with `pytest -p off_rule6_svg_clean <TARGET>`: the target test must fail.
On import it patches the guard out and adds its name to `FACTORY_TEST_PLUGINS`, so
subprocesses carry the same switch-off.
"""

import os

from app_factory import pitch_svg

TARGET = "tests/test_m23_pitch.py::test_p3_a_dirty_page_is_cleaned_before_it_is_rendered"
_NAME = "off_rule6_svg_clean"


def _clean_off(text: str) -> str:
    return text


pitch_svg.clean_svg = _clean_off

_plugins = [m for m in os.environ.get("FACTORY_TEST_PLUGINS", "").split(",") if m]
if _NAME not in _plugins:
    _plugins.append(_NAME)
os.environ["FACTORY_TEST_PLUGINS"] = ",".join(_plugins)
