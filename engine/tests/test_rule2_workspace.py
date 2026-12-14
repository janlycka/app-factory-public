"""B3, hard rule 2: the built-in builder reads and writes only inside its workspace,
checked after resolving symlinks (ADR-005 sections 2, 5, 10.6). Every case goes through
the tool loop with scripted replies and uses names that pass every other check.

The browser check serves a `file://` request only inside the workspace (ADR-005 10.2):
`webcheck.served_file`, called directly (no browser), refuses `../`, an absolute path
outside and a symlink pointing out (M2 fix 1, finding 5). The host case (a `file://` URL
with a host other than empty or `localhost`) is not a containment case and lives in
`test_m2_b5_web_checks.py`.

Switch-off: `off_rule2_contained` (every test here goes red). Positive cases live in
`test_m2_b2_builder_tools.py`."""

import os
from pathlib import Path
from typing import Any

import pytest
from langchain_core.messages import ToolMessage

from app_factory import webcheck
from app_factory.builder import BuiltinBuilder
from app_factory.plugs import BuildRequest
from app_factory.scripted import ScriptedModels, calls, say
from app_factory.types import ModelCallRecord

SECRET = "outside-secret-7f3a"


class NullSink:
    def budget(self) -> str | None:
        return None

    def book(self, call: ModelCallRecord) -> None:
        pass


@pytest.fixture
def ws(tmp_path: Path) -> Path:
    path = tmp_path / "ws"
    path.mkdir()
    return path


@pytest.fixture
def outside(tmp_path: Path) -> Path:
    path = tmp_path / "outside"
    path.mkdir()
    (path / "secret.txt").write_text(SECRET)
    return path


def _run(ws: Path, *items: tuple[str, dict[str, Any]]) -> tuple[list[str], list[str]]:
    script = ScriptedModels({"builder:r0:s1": calls(*items), "builder:r0:s2": say("done")})
    outcomes: list[str] = []
    BuiltinBuilder().build(
        BuildRequest(
            run_id="r-20261204-0a0b0c",
            workspace=ws,
            spec={"title": "T", "text": "A page."},
            standards=[],
            findings=[],
            round=0,
            max_builder_calls=5,
            models=script,
            sink=NullSink(),
            on_tool=lambda tool, outcome, ms, facts=None: outcomes.append(outcome),
            # a passing probe: the done check (ADR-009) is not what these tests are about
            run_check=lambda name: {"passed": True, "items": []},
        )
    )
    texts = [str(m.content) for m in script.calls[1].messages if isinstance(m, ToolMessage)]
    return texts, outcomes


def test_write_dotdot_is_refused(ws: Path, tmp_path: Path) -> None:
    texts, outcomes = _run(ws, ("write_file", {"path": "../x.html", "content": "pwned"}))
    assert outcomes == ["refused"]
    assert texts[0].startswith("refused: path:")
    assert not (tmp_path / "x.html").exists()


def test_write_through_a_symlinked_folder_is_refused(ws: Path, outside: Path) -> None:
    os.symlink(outside, ws / "link")
    texts, outcomes = _run(ws, ("write_file", {"path": "link/x.html", "content": "pwned"}))
    assert outcomes == ["refused"]
    assert texts[0].startswith("refused: path:")
    assert not (outside / "x.html").exists()


def test_write_an_absolute_path_is_refused(ws: Path, outside: Path) -> None:
    target = outside / "abs.html"
    texts, outcomes = _run(ws, ("write_file", {"path": str(target), "content": "pwned"}))
    assert outcomes == ["refused"]
    assert texts[0].startswith("refused: path:")
    assert not target.exists()


def test_read_an_absolute_path_is_refused(ws: Path, outside: Path) -> None:
    texts, outcomes = _run(ws, ("read_file", {"path": str(outside / "secret.txt")}))
    assert outcomes == ["refused"]
    assert SECRET not in texts[0]


def test_read_dotdot_is_refused(ws: Path, outside: Path) -> None:
    texts, outcomes = _run(ws, ("read_file", {"path": "../outside/secret.txt"}))
    assert outcomes == ["refused"]
    assert SECRET not in texts[0]


def test_read_through_a_symlinked_file_is_refused(ws: Path, outside: Path) -> None:
    os.symlink(outside / "secret.txt", ws / "notes.txt")
    texts, outcomes = _run(ws, ("read_file", {"path": "notes.txt"}))
    assert outcomes == ["refused"]
    assert SECRET not in texts[0]


def test_list_outside_is_refused(ws: Path, outside: Path) -> None:
    texts, outcomes = _run(
        ws, ("list_files", {"path": ".."}), ("list_files", {"path": str(outside)})
    )
    assert outcomes == ["refused", "refused"]
    assert all("secret.txt" not in t for t in texts)


# --- the browser check's file server (webcheck.served_file) ---


def test_served_file_refuses_dotdot(ws: Path, outside: Path) -> None:
    (ws / "index.html").write_text("<h1>x</h1>")
    url = (ws / "index.html").as_uri().rsplit("/", 1)[0] + "/../outside/secret.txt"
    assert webcheck.served_file(ws, url) is None


def test_served_file_refuses_an_absolute_path_outside(ws: Path, outside: Path) -> None:
    assert webcheck.served_file(ws, (outside / "secret.txt").as_uri()) is None


def test_served_file_refuses_a_symlink_out(ws: Path, outside: Path) -> None:
    os.symlink(outside / "secret.txt", ws / "link.txt")
    assert webcheck.served_file(ws, (ws / "link.txt").as_uri()) is None
