"""C9: the switch-off harness (ADR-002 section 8). For every `tests/off_*.py` plugin,
`pytest -p off_<x> <TARGET>` must fail every test in the target (zero passed, read from the
junit XML), and the same target without the plugin must pass, so the red comes from the
plugin. The seven plugins of ADR-002 section 8, the three of ADR-003 section 8 and the one
of ADR-004 section 3 (`off_rule9_key_host`) and the two of ADR-005 section 5
(`off_rule2_contained`, `off_rule3_checks`) and the one of ADR-006 section 3
(`off_rule8_override`) and the one of ADR-007 section 8 (`off_rule9_github_host`) and the
two of ADR-009 section 10 (`off_rule11_guard`, `off_rule11_done`) and the four of ADR-017
section 10 (`off_rule9_outside_env`, `off_rule2_outside_workspace`, `off_rule2_outside_git`,
`off_rule4_outside_group`): twenty-one, must exist.

`EXTRA_TARGETS` (ADR-017 section 10): existing plugins whose guard the outside builder
also calls, each with a second target run the same way (every test red with the plugin,
green without).

Each pytest run is a subprocess on a clean tree. The plugins are never imported here: an
import patches the guard in this very process. `TARGET` is read from the source with `ast`.
"""

import ast
import os
import subprocess
import sys
import xml.etree.ElementTree as ET
from pathlib import Path

import pytest

TESTS_DIR = Path(__file__).resolve().parent
ENGINE_DIR = TESTS_DIR.parent
TIMEOUT = 180.0
REQUIRED = {
    "off_rule1_build",
    "off_rule1_publish",
    "off_rule4",
    "off_rule5",
    "off_rule9_token",
    "off_rule9_host",
    "off_rule9_env",
    "off_rule2_contained",
    "off_rule3_checks",
    "off_rule8_approved",
    "off_rule8_cite",
    "off_rule8_status",
    "off_rule9_key_host",
    "off_rule8_override",
    "off_rule9_github_host",
    "off_rule11_guard",
    "off_rule11_done",
    "off_rule9_outside_env",
    "off_rule2_outside_workspace",
    "off_rule2_outside_git",
    "off_rule4_outside_group",
    "off_rule11_criteria_tests",  # M16 (ADR-019 section 16)
    "off_rule9_flutter_sandbox",  # M16
    "off_rule1_pubspec",  # M16
    "off_rule1_emulator_only",  # M16
    "off_rule1_install",  # M18 (ADR-021 section 1)
    "off_rule9_user_adb_env",  # M18 close-out (ADR-021 section 1, the user's adb)
    "off_rule2_readme",  # M19 close-out (ADR-022 section 1, the README never followed)
    "off_rule6_spec_name",  # M21 R1
    "off_rule6_data_blocks",  # M21 R1
    "off_rule7_unknown_cost",  # M21 R1
    "off_rule7_worst_case",  # M21 R1
    "off_rule10_trace",  # M21 R1
    "off_rule6_svg_clean",  # M23 P3 (ADR-026 section 4)
    "off_mark_done",  # M56 E4 (ADR-033)
}
EXTRA_TARGETS = [
    ("off_rule11_guard", "tests/test_m11_x11_guard.py"),
    ("off_rule11_done", "tests/test_m11_x7_false_done.py"),
    # M20 close-out: the setup checklist's browser probe runs with `config.child_env()`
    (
        "off_rule9_env",
        "tests/test_m20_k3_setup_safety.py::test_k4_child_env_has_no_key_and_its_own_session",
    ),
]
PLUGINS = sorted(p.stem for p in TESTS_DIR.glob("off_*.py"))


def _target(module: str) -> str:
    tree = ast.parse((TESTS_DIR / f"{module}.py").read_text(encoding="utf-8"))
    for node in tree.body:
        if (
            isinstance(node, ast.Assign)
            and any(isinstance(t, ast.Name) and t.id == "TARGET" for t in node.targets)
            and isinstance(node.value, ast.Constant)
            and isinstance(node.value.value, str)
        ):
            return node.value.value
    raise AssertionError(f"{module} has no TARGET string")


def _env() -> dict[str, str]:
    env = dict(os.environ)
    env.pop("FACTORY_TEST_PLUGINS", None)  # each run starts with no switch-off
    env.pop("PYTEST_ADDOPTS", None)
    return env


def _run_pytest(target: str, xml: Path, plugin: str | None) -> dict[str, str]:
    """Run the target in a subprocess; return each test case's outcome by its name."""
    args = ["uv", "run", "pytest"]
    if plugin is not None:
        args += ["-p", plugin]
    args += [target, "-q", f"--junitxml={xml}", "-p", "no:cacheprovider"]
    done = subprocess.run(
        args,
        cwd=ENGINE_DIR,
        env=_env(),
        capture_output=True,
        text=True,
        timeout=TIMEOUT,
        check=False,
    )
    assert xml.exists(), f"no junit XML: exit {done.returncode}\n{done.stdout[-2000:]}"
    outcomes: dict[str, str] = {}
    for case in ET.parse(xml).getroot().iter("testcase"):
        name = f"{case.get('classname')}::{case.get('name')}"
        kinds = {child.tag for child in case} & {"failure", "error", "skipped"}
        outcome = "failed" if kinds & {"failure", "error"} else kinds.pop() if kinds else "passed"
        # a test can have both a passing call and an erroring teardown: failed wins
        if outcomes.get(name) != "failed":
            outcomes[name] = outcome
    return outcomes


def test_the_twenty_one_plugins_of_adr_002_to_017_exist() -> None:
    assert len(REQUIRED) == 35
    assert set(PLUGINS) >= REQUIRED
    for module in PLUGINS:
        assert (ENGINE_DIR / _target(module).split("::")[0]).is_file(), module


def _red_with_green_without(module: str, target: str, tmp_path: Path) -> None:
    on = _run_pytest(target, tmp_path / "on.xml", module)
    assert on, f"{module}: no tests ran"
    passed = sorted(name for name, outcome in on.items() if outcome != "failed")
    assert passed == [], f"{module}: not red: {passed}"

    off = _run_pytest(target, tmp_path / "off.xml", None)
    assert set(off) == set(on)
    not_green = sorted(name for name, outcome in off.items() if outcome != "passed")
    assert not_green == [], f"{target} fails without the plugin: {not_green}"


@pytest.mark.parametrize("module", PLUGINS)
def test_plugin_turns_every_target_test_red(module: str, tmp_path: Path) -> None:
    _red_with_green_without(module, _target(module), tmp_path)


@pytest.mark.parametrize(("module", "target"), EXTRA_TARGETS)
def test_plugin_turns_every_extra_target_test_red(module: str, target: str, tmp_path: Path) -> None:
    assert module in REQUIRED and (ENGINE_DIR / target.split("::")[0]).is_file()
    _red_with_green_without(module, target, tmp_path)


@pytest.mark.parametrize("module", PLUGINS)
def test_plugin_is_carried_into_subprocesses(module: str) -> None:
    """Importing the plugin names it in `FACTORY_TEST_PLUGINS`, which `tests/proc.py`
    imports again in the `factory` child process."""
    code = f"import os, {module}; print(os.environ['FACTORY_TEST_PLUGINS'])"
    env = _env()
    env["PYTHONPATH"] = "tests"
    done = subprocess.run(
        [sys.executable, "-c", code],
        cwd=ENGINE_DIR,
        env=env,
        capture_output=True,
        text=True,
        timeout=60,
        check=False,
    )
    assert done.returncode == 0, done.stderr
    assert done.stdout.strip().split(",") == [module]
