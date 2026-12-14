"""B2: the builder's four tools and their limits (ADR-005 section 2, 10.4, 10.9).

list (500 entries, `.git` hidden, the root may be listed), read (50 000 characters), write
(200 000 characters, 50 files, 2 MB, extensions, never under `.git/`, never `CLAUDE.md` or
`AGENTS.md`, no dot-folder or dot-file, no other agent instruction file, atomic), run_check
(a known name reaches the checker). A refusal is a result naming the field and the reason,
never the value. Tools are driven through the loop."""

import os
from pathlib import Path
from typing import Any

import pytest
from langchain_core.messages import ToolMessage

from app_factory.builder import BuiltinBuilder
from app_factory.check_names import CHECK_NAMES, PROBE
from app_factory.plugs import BuildRequest
from app_factory.scripted import ScriptedModels, calls, say
from app_factory.types import ModelCallRecord


class ListSink:
    def budget(self) -> str | None:
        return None

    def book(self, call: ModelCallRecord) -> None:
        pass


def _run(
    ws: Path, *items: tuple[str, dict[str, Any]], checks: list[str] | None = None
) -> tuple[list[str], list[str], dict[str, Any]]:
    """Run one step making `items`, then a final step. The tool results' texts, the
    outcomes, and the build result."""
    script = ScriptedModels({"builder:r0:s1": calls(*items), "builder:r0:s2": say("done")})
    outcomes: list[str] = []
    seen = checks if checks is not None else []

    def run_check(name: str) -> dict[str, Any]:
        seen.append(name)
        return {"passed": name != "console-clean", "detail": "2"}

    result = BuiltinBuilder().build(
        BuildRequest(
            run_id="r-20261204-0a0b0c",
            workspace=ws,
            spec={"title": "T", "text": "A page."},
            standards=[],
            findings=[],
            round=0,
            max_builder_calls=5,
            models=script,
            sink=ListSink(),
            run_check=run_check,
            on_tool=lambda tool, outcome, ms, facts=None: outcomes.append(outcome),
        )
    )
    msgs = [m for m in script.calls[1].messages if isinstance(m, ToolMessage)]
    return [str(m.content) for m in msgs], outcomes, result


@pytest.fixture
def ws(tmp_path: Path) -> Path:
    path = tmp_path / "ws"
    path.mkdir()
    return path


def _files(ws: Path) -> list[str]:
    return sorted(str(p.relative_to(ws)) for p in ws.rglob("*") if p.is_file())


# --- list_files ---


def test_list_root_hides_git_and_marks_folders(ws: Path) -> None:
    (ws / "css").mkdir()
    (ws / "css" / "site.css").write_text("x")
    (ws / "index.html").write_text("x")
    (ws / ".git").mkdir()
    (ws / ".git" / "config").write_text("x")
    for args in ({}, {"path": "."}, {"path": ""}):
        texts, outcomes, _ = _run(ws, ("list_files", args))
        assert outcomes == ["ok"]
        lines = texts[0].splitlines()
        assert lines == ["css/", "css/site.css", "index.html"]


def test_list_a_subfolder(ws: Path) -> None:
    (ws / "css").mkdir()
    (ws / "css" / "site.css").write_text("x")
    (ws / "index.html").write_text("x")
    texts, _, _ = _run(ws, ("list_files", {"path": "css"}))
    assert texts[0].splitlines() == ["css/site.css"]


def test_list_at_most_500_entries(ws: Path) -> None:
    for i in range(600):
        (ws / f"f{i:03}.txt").write_text("")
    texts, outcomes, _ = _run(ws, ("list_files", {}))
    lines = texts[0].splitlines()
    assert outcomes == ["ok"]
    assert len([ln for ln in lines if ln.startswith("f")]) == 500
    assert "500" in lines[-1]


def test_list_a_missing_folder_is_a_result(ws: Path) -> None:
    texts, outcomes, _ = _run(ws, ("list_files", {"path": "nope-xyzzy"}))
    assert outcomes == ["error"]
    assert "path" in texts[0] and "nope-xyzzy" not in texts[0]


# --- read_file ---


def test_read_is_cut_at_50000_characters(ws: Path) -> None:
    (ws / "big.txt").write_text("a" * 60_000)
    (ws / "small.txt").write_text("hello")
    texts, outcomes, _ = _run(
        ws, ("read_file", {"path": "big.txt"}), ("read_file", {"path": "small.txt"})
    )
    assert outcomes == ["ok", "ok"]
    assert texts[0].startswith("a" * 50_000)
    assert "a" * 50_001 not in texts[0]
    assert "cut" in texts[0]
    assert texts[1] == "hello"


def test_read_missing_file_or_folder_is_a_result(ws: Path) -> None:
    (ws / "dir").mkdir()
    texts, outcomes, _ = _run(
        ws, ("read_file", {"path": "missing-xyzzy.html"}), ("read_file", {"path": "dir"})
    )
    assert outcomes == ["error", "error"]
    assert all(t.startswith("error: path:") for t in texts)
    assert "xyzzy" not in texts[0]


def test_read_root_is_refused(ws: Path) -> None:
    texts, outcomes, _ = _run(ws, ("read_file", {"path": "."}))
    assert outcomes[0] in ("refused", "error")
    assert texts[0].split(":")[1].strip() == "path"


# --- write_file ---


def test_written_files_are_readable_web_files(ws: Path) -> None:
    """A delivered page is served or opened by others: mode 0644, not mkstemp's 0600."""
    _, outcomes, _ = _run(ws, ("write_file", {"path": "index.html", "content": "<p>1</p>"}))
    assert outcomes == ["ok"]
    assert (ws / "index.html").stat().st_mode & 0o777 == 0o644


def test_write_creates_parent_folders_atomically(ws: Path) -> None:
    texts, outcomes, result = _run(
        ws,
        ("write_file", {"path": "js/app/main.js", "content": "let a = 1;"}),
        ("write_file", {"path": "index.html", "content": "<p>1</p>"}),
        ("write_file", {"path": "index.html", "content": "<p>2</p>"}),
    )
    assert outcomes == ["ok", "ok", "ok"]
    assert (ws / "js" / "app" / "main.js").read_text() == "let a = 1;"
    assert (ws / "index.html").read_text() == "<p>2</p>"
    assert _files(ws) == ["index.html", "js/app/main.js"]  # no temp file left
    assert result["files"] == ["js/app/main.js", "index.html"]
    assert "characters" in texts[0]


@pytest.mark.parametrize(
    "ext", [".html", ".htm", ".css", ".js", ".mjs", ".json", ".svg", ".md", ".txt"]
)
def test_allowed_extensions(ws: Path, ext: str) -> None:
    _, outcomes, _ = _run(ws, ("write_file", {"path": f"a{ext.upper()}", "content": "x"}))
    assert outcomes == ["ok"]


@pytest.mark.parametrize(
    ("path", "field"),
    [
        ("evil-xyzzy.sh", "path"),
        ("run-xyzzy.py", "path"),
        ("noext-xyzzy", "path"),
        (".git/hooks-xyzzy.html", "path"),
        ("sub/.git/x-xyzzy.html", "path"),
        ("CLAUDE.md", "path"),
        ("docs/claude.MD", "path"),
        ("AGENTS.md", "path"),
        ("agents.md", "path"),
        # M2 fix 1, finding 3: dot-folders, dot-files and other agent instruction files
        (".claude/settings.json", "path"),
        (".vscode/tasks.json", "path"),
        (".github/copilot-instructions.md", "path"),
        ("docs/copilot-instructions.md", "path"),
        (".cursorrules", "path"),
        (".hidden-xyzzy.html", "path"),
        ("sub/.cache-xyzzy/x.html", "path"),
        ("CLAUDE.local.md", "path"),
        ("claude-xyzzy.md", "path"),
        ("Agents-xyzzy.MD", "path"),
        ("GEMINI.md", "path"),
        ("gemini-xyzzy.md", "path"),
        (".", "path"),
        ("", "path"),
    ],
)
def test_write_refusals_name_the_field_not_the_value(ws: Path, path: str, field: str) -> None:
    texts, outcomes, result = _run(ws, ("write_file", {"path": path, "content": "x"}))
    assert outcomes == ["refused"]
    assert texts[0].startswith(f"refused: {field}:")
    if len(path) > 1:
        assert path.lower() not in texts[0].lower()
    assert "xyzzy" not in texts[0]
    assert _files(ws) == []
    assert result["files"] == []


def test_write_through_a_symlink_into_git_is_refused(ws: Path) -> None:
    (ws / ".git").mkdir()
    os.symlink(ws / ".git", ws / "docs")
    _, outcomes, _ = _run(ws, ("write_file", {"path": "docs/x.html", "content": "x"}))
    assert outcomes == ["refused"]
    assert list((ws / ".git").iterdir()) == []


def test_content_over_200000_characters_is_refused(ws: Path) -> None:
    texts, outcomes, _ = _run(
        ws,
        ("write_file", {"path": "a.txt", "content": "q" * 200_001}),
        ("write_file", {"path": "b.txt", "content": "q" * 200_000}),
    )
    assert outcomes == ["refused", "ok"]
    assert texts[0].startswith("refused: content:")
    assert "qqqq" not in texts[0]
    assert _files(ws) == ["b.txt"]


def test_at_most_50_files(ws: Path) -> None:
    for i in range(50):
        (ws / f"f{i}.txt").write_text("x")
    texts, outcomes, _ = _run(
        ws,
        ("write_file", {"path": "one-more.txt", "content": "x"}),
        ("write_file", {"path": "f3.txt", "content": "overwrite is fine"}),
    )
    assert outcomes == ["refused", "ok"]
    assert texts[0].startswith("refused: files:")
    assert not (ws / "one-more.txt").exists()
    assert (ws / "f3.txt").read_text() == "overwrite is fine"


def test_at_most_2_mb_in_the_workspace(ws: Path) -> None:
    for i in range(11):
        (ws / f"f{i}.txt").write_text("z" * 190_000)  # 2 090 000 bytes
    texts, outcomes, _ = _run(
        ws,
        ("write_file", {"path": "new.txt", "content": "z" * 10_000}),
        ("write_file", {"path": "f0.txt", "content": "small"}),
    )
    assert outcomes == ["refused", "ok"]
    assert texts[0].startswith("refused: size:")
    assert not (ws / "new.txt").exists()


def test_arguments_of_the_wrong_type_are_refused(ws: Path) -> None:
    texts, outcomes, _ = _run(
        ws,
        ("write_file", {"path": 3, "content": "x"}),
        ("write_file", {"path": "a.html"}),
        ("read_file", {}),
        ("run_check", {"name": ["index-exists"]}),
    )
    assert outcomes == ["refused"] * 4
    assert texts[0].startswith("refused: path:")
    assert texts[1].startswith("refused: content:")
    assert texts[2].startswith("refused: path:")
    assert texts[3].startswith("refused: name:")


# --- run_check ---


def test_run_check_with_a_known_name_reaches_the_checker(ws: Path) -> None:
    seen: list[str] = []
    texts, outcomes, _ = _run(
        ws,
        *[("run_check", {"name": n}) for n in CHECK_NAMES],
        checks=seen,
    )
    assert seen == [*CHECK_NAMES, PROBE]  # then the done check's probe (ADR-009 section 6)
    assert outcomes == ["ok"] * len(CHECK_NAMES)
    assert texts[0] == "index-exists: passed; detail: 2"
    assert texts[2] == "console-clean: failed; detail: 2"


def test_a_failing_checker_is_a_result(ws: Path) -> None:
    script = ScriptedModels(
        {
            "builder:r0:s1": calls(("run_check", {"name": "page-opens"})),
            "builder:r0:s2": say("done"),
        }
    )
    outcomes: list[str] = []

    def broken(name: str) -> dict[str, Any]:
        if name == PROBE:  # the done check's probe works (ADR-009 section 6)
            return {"passed": True, "items": []}
        raise RuntimeError("browser gone")

    result = BuiltinBuilder().build(
        BuildRequest(
            run_id="r-20261204-0a0b0c",
            workspace=ws,
            spec={},
            standards=[],
            findings=[],
            round=0,
            max_builder_calls=5,
            models=script,
            sink=ListSink(),
            run_check=broken,
            on_tool=lambda tool, outcome, ms, facts=None: outcomes.append(outcome),
        )
    )
    assert result["status"] == "done"
    assert outcomes == ["error"]
    msg = next(m for m in script.calls[1].messages if isinstance(m, ToolMessage))
    assert str(msg.content).startswith("error: name:")
    assert "browser gone" not in str(msg.content)


def test_a_symlink_onto_a_dot_folder_is_refused(ws: Path) -> None:
    (ws / ".vscode").mkdir()
    os.symlink(ws / ".vscode", ws / "conf")
    _, outcomes, _ = _run(ws, ("write_file", {"path": "conf/tasks.json", "content": "{}"}))
    assert outcomes == ["refused"]
    assert list((ws / ".vscode").iterdir()) == []


def test_plain_names_are_still_written(ws: Path) -> None:
    _, outcomes, _ = _run(
        ws,
        ("write_file", {"path": "css/site.css", "content": "x"}),
        ("write_file", {"path": "docs/notes.md", "content": "x"}),
        ("write_file", {"path": "agent.html", "content": "x"}),
    )
    assert outcomes == ["ok", "ok", "ok"]
