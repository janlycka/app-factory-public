"""B4, hard rule 3: the built-in builder runs only checks from the fixed list
(`check_names.CHECK_NAMES`); no tool accepts a command line (ADR-005 sections 2, 5, 10.5).

Switch-off: `off_rule3_checks` (every test here goes red). The plugin runs nothing: the
checker here is a fake that only records the names it gets. Known names reaching the checker
are tested in `test_m2_b2_builder_tools.py`."""

import subprocess
from pathlib import Path
from typing import Any

import pytest
from langchain_core.messages import ToolMessage

from app_factory import builder
from app_factory.builder import BuiltinBuilder
from app_factory.check_names import PROBE
from app_factory.plugs import BuildRequest
from app_factory.scripted import ScriptedModels, call, say
from app_factory.types import ModelCallRecord

NOT_CHECKS = [
    "touch pwned",
    "rm -rf /",
    "index-exists; touch pwned",
    "index-exists && touch pwned",
    "$(touch pwned)",
    "INDEX-EXISTS",
    "index-exists ",
    "",
    "pytest",
]


class NullSink:
    def budget(self) -> str | None:
        return None

    def book(self, call: ModelCallRecord) -> None:
        pass


@pytest.mark.parametrize("name", NOT_CHECKS)
def test_require_known_check_refuses(name: str) -> None:
    with pytest.raises(builder.UnknownCheckError):
        builder.require_known_check(name)


@pytest.mark.parametrize("name", NOT_CHECKS)
def test_run_check_tool_refuses_and_runs_nothing(
    name: str, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    ws = tmp_path / "ws"
    ws.mkdir()
    monkeypatch.chdir(ws)
    spawned: list[Any] = []

    def no_popen(*args: Any, **kwargs: Any) -> Any:
        spawned.append(args)
        raise AssertionError("a process was started")

    monkeypatch.setattr(subprocess, "Popen", no_popen)
    seen: list[str] = []
    outcomes: list[str] = []

    def fake_check(n: str) -> dict[str, Any]:
        seen.append(n)
        return {"passed": True, "detail": ""}

    script = ScriptedModels(
        {"builder:r0:s1": call("run_check", {"name": name}), "builder:r0:s2": say("done")}
    )
    BuiltinBuilder().build(
        BuildRequest(
            run_id="r-20261204-0a0b0c",
            workspace=ws,
            spec={},
            standards=[],
            findings=[],
            round=0,
            max_builder_calls=5,
            models=script,
            sink=NullSink(),
            run_check=fake_check,
            on_tool=lambda tool, outcome, ms, facts=None: outcomes.append(outcome),
        )
    )
    assert seen == [PROBE]  # only the done check's probe (ADR-009 section 6)
    assert spawned == []
    assert outcomes == ["refused"]
    msg = next(m for m in script.calls[1].messages if isinstance(m, ToolMessage))
    text = str(msg.content)
    assert text.startswith("refused: name:")
    if name.strip():
        assert name not in text
    assert not (ws / "pwned").exists()
    assert list(ws.iterdir()) == []
