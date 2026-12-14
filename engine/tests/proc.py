"""Start the `factory` CLI in a real subprocess (ADR-002 section 8).

The child imports every module named in `FACTORY_TEST_PLUGINS` before the CLI, so a
switch-off plugin loaded in pytest (which appends its name there) is active in the child
too. The child runs with cwd `engine/` and `PYTHONPATH=tests`, the environment inherited
plus `FACTORY_DATA_DIR`, `FACTORY_ENV_FILE` and the given extras.
"""

import os
import re
import secrets
import signal
import subprocess
import sys
from collections.abc import Mapping
from pathlib import Path

ENGINE_DIR = Path(__file__).resolve().parents[1]
BOOT = (
    "import os, importlib, sys; "
    "[importlib.import_module(m) for m in "
    "os.environ.get('FACTORY_TEST_PLUGINS','').split(',') if m]; "
    "from app_factory.cli import main; sys.exit(main())"
)
TIMEOUT = 60.0
MARK = "FACTORY_TEST_MARK"
"""Set afresh in every test process (a nested pytest gets its own): every process started
from here inherits it (the check subprocess passes it on through `child_env()`, Playwright
to Chromium), so `own_chrome_pids` finds this test process's Chromium, also one orphaned
and reparented to init, and never another worktree's."""
os.environ[MARK] = f"{os.getpid()}-{secrets.token_hex(4)}"
RUN_ID = re.compile(r"\br-\d{8}-[0-9a-f]{6}\b")


def factory_env(data_dir: Path, extra: Mapping[str, str] | None = None) -> dict[str, str]:
    env = dict(os.environ)
    env["PYTHONPATH"] = "tests"
    env["FACTORY_DATA_DIR"] = str(data_dir)
    env["FACTORY_ENV_FILE"] = str(data_dir.parent / ".env")
    env.pop("FACTORY_SCENARIO", None)
    env.update(extra or {})
    return env


def command(args: list[str]) -> list[str]:
    return [sys.executable, "-c", BOOT, *args]


def run_factory(
    args: list[str],
    data_dir: Path,
    extra: Mapping[str, str] | None = None,
    timeout: float = TIMEOUT,
) -> subprocess.CompletedProcess[str]:
    """Run `factory <args>` to completion; never leaves the process behind."""
    return subprocess.run(
        command(args),
        cwd=ENGINE_DIR,
        env=factory_env(data_dir, extra),
        capture_output=True,
        text=True,
        timeout=timeout,
        check=False,
    )


def start_factory(
    args: list[str], data_dir: Path, extra: Mapping[str, str] | None = None
) -> subprocess.Popen[str]:
    """Start `factory <args>` in the background; the caller must `kill` it (see `kill`)."""
    return subprocess.Popen(
        command(args),
        cwd=ENGINE_DIR,
        env=factory_env(data_dir, extra),
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
        text=True,
    )


def kill(proc: subprocess.Popen[str]) -> None:
    """SIGKILL the process (if still running) and reap it."""
    if proc.poll() is None:
        proc.send_signal(signal.SIGKILL)
    proc.wait(timeout=10)


def run_id_of(output: str) -> str:
    match = RUN_ID.search(output)
    assert match is not None, "no run id in the output"
    return match.group(0)


def own_chrome_pids() -> set[int]:
    """Live `chrome-headless-shell` processes that carry this test process's `MARK`."""
    needle = f"{MARK}={os.environ[MARK]}".encode() + b"\0"
    found: set[int] = set()
    for entry in Path("/proc").iterdir():
        if not entry.name.isdigit():
            continue
        try:
            if b"chrome-headless-shell" not in (entry / "cmdline").read_bytes():
                continue
            if needle in (entry / "environ").read_bytes():
                found.add(int(entry.name))
        except OSError:  # gone, or not ours to read
            continue
    return found
