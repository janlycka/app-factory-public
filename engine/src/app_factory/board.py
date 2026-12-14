"""M34 E2 (ADR-031): the dashboard's live board, `GET /board`.

`FACTORY_BOARD_SCRIPT` names a Python script; the engine runs exactly
`[<python>, <script>, "--json"]` (an argument list, never a shell, no other argument) with
the hard rule 9 child environment (no keys, no token) and a 30 s deadline. At most one run
at a time: a lock, and an answer younger than 5 s is served again without running the
script. The script's JSON is passed through to the desktop as it is; nothing it prints
changes a stage, a limit or a rule (hard rule 6).
"""

from __future__ import annotations

import json
import subprocess
import sys
import threading
import time
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from app_factory import config

TIMEOUT_SECONDS = 30.0
CACHE_SECONDS = 5.0
NOT_SET_UP = "board not set up"


class BoardNotSetUp(Exception):
    """No script set, or the file is missing: 404."""


class BoardFailed(Exception):
    """The script failed, timed out or printed no JSON: 502 with a short reason."""


@dataclass(frozen=True)
class _Answer:
    body: dict[str, Any]
    at: float


class Board:
    """The board script's last answer. `script`: `Settings.board_script` (None: not set
    up). `timeout` and `cache_seconds` are for tests."""

    def __init__(
        self,
        script: Path | None,
        *,
        timeout: float = TIMEOUT_SECONDS,
        cache_seconds: float = CACHE_SECONDS,
    ) -> None:
        self.script = script
        self.timeout = timeout
        self.cache_seconds = cache_seconds
        self._lock = threading.Lock()
        self._last: _Answer | None = None

    def read(self) -> dict[str, Any]:
        """`{"board": <json>, "read_at": iso}`. Raises `BoardNotSetUp` or `BoardFailed`."""
        script = self.script
        if script is None or not script.is_file():
            raise BoardNotSetUp(NOT_SET_UP)
        with self._lock:  # a second request waits, then gets the fresh answer
            last = self._last
            if last is not None and time.monotonic() - last.at < self.cache_seconds:
                return last.body
            board = _run(script, self.timeout)
            body = {"board": board, "read_at": datetime.now(UTC).isoformat()}
            self._last = _Answer(body, time.monotonic())
            return body


def _run(script: Path, timeout: float) -> Any:
    argv = [sys.executable or "python3", str(script), "--json"]
    try:
        done = subprocess.run(  # an argument list, no shell
            argv,
            capture_output=True,
            timeout=timeout,
            env=config.child_env(),
            stdin=subprocess.DEVNULL,
            check=False,
        )
    except subprocess.TimeoutExpired:
        raise BoardFailed(f"board script timed out after {timeout:g} s") from None
    except OSError as exc:
        raise BoardFailed(f"board script did not start ({type(exc).__name__})") from None
    if done.returncode != 0:
        raise BoardFailed(f"board script exited with {done.returncode}")
    try:
        return json.loads(done.stdout)
    except (ValueError, UnicodeDecodeError):
        raise BoardFailed("board script printed no JSON") from None


def board_of(engine: object) -> Board:
    """A board over the engine's `settings.board_script`; an engine without settings (a
    test fake) has none."""
    script = getattr(getattr(engine, "settings", None), "board_script", None)
    return Board(script if isinstance(script, Path) else None)
