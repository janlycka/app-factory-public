"""M21 R3: every push and pull request runs the scripted engine checks."""

import re
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[2]
ENGINE_COMMANDS = ("cd engine && ", "engine/.venv/bin/")


def test_ci_runs_the_scripted_engine_checks() -> None:
    text = (ROOT / ".github/workflows/check.yml").read_text(encoding="utf-8")
    workflow = yaml.safe_load(text)
    assert workflow["on"] == {"push": None, "pull_request": None}
    assert workflow["env"]["FACTORY_MODE"] == "scripted"
    assert not re.search(r"\bsecrets\s*[.\[]", text, re.IGNORECASE)

    job = workflow["jobs"]["engine"]
    assert "if" not in job
    assert job.get("env", {}).get("FACTORY_MODE", "scripted") == "scripted"
    steps = job["steps"]
    (setup_uv,) = [step for step in steps if step.get("uses", "").startswith("astral-sh/setup-uv@")]
    assert setup_uv["with"]["python-version"] == "3.12"

    # The guard tests require working Bubblewrap, even though no Flutter SDK is needed.
    run_steps = [step["run"] for step in steps if "run" in step]
    pytest_step = run_steps.index("cd engine && uv run pytest -q")
    assert any("/usr/bin/bwrap --unshare-all " in run for run in run_steps[:pytest_step])

    justfile = (ROOT / "justfile").read_text(encoding="utf-8")
    check_recipe = justfile.split("\ncheck:\n", 1)[1].split("\n\n", 1)[0]
    recipe_lines = map(str.strip, check_recipe.splitlines())
    expected = [line for line in recipe_lines if line.startswith(ENGINE_COMMANDS)]
    assert expected

    commands = []
    for step in steps:
        lines = [line.strip() for line in step.get("run", "").splitlines()]
        checks = [line for line in lines if line.startswith(ENGINE_COMMANDS)]
        if checks:
            assert "if" not in step
            assert not step.get("continue-on-error", False)
            assert step.get("env", {}).get("FACTORY_MODE", "scripted") == "scripted"
            commands.extend(checks)
    assert commands == expected
