"""A4 and A5 (ADR-022 section 1): spec, criteria and assumption text are data (hard rule 6).
In the README they cannot start a heading, a rule, a list item, a quote, a code fence or
HTML: newlines in criteria and assumptions become spaces, and a spec line that would start
one gets a `\\` before its first character (or before the `.` or `)` after its digits).
A `README.md` the builder wrote, or a link to a file outside the workspace, is replaced
at delivery; the outside file is unchanged.

Offline: the scripted model."""

import os
import re
from collections.abc import Iterator
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import pytest

from app_factory import readme
from app_factory.config import Settings
from app_factory.plugs import BuildRequest, ScriptedBuilder, contained_path
from app_factory.runner import auto_approve
from apps_helpers import Harness, git, harness

HEADINGS = [
    "# Scripted app",
    "## How to start it",
    "## What was checked",
    "## What was assumed",
    "## Made by App Factory",
]

NASTY = "\n".join(
    [
        "  # x",
        "x",
        "===",
        "x",
        "---",
        "```",
        "code",
        "```",
        "<h2>x</h2>",
        "1. x",
        "2) y",
        "> x",
        "+ p",
        "* q",
        "- r",
        "| a | b |",
        "~~~",
        "___",
        "        indented",
        "[x]: https://evil.example",
        "[^1]: x",
        "a | b",
        ":--- | :---",
        "c | d",
    ]
)

_BLOCK = [
    ("heading", re.compile(r"^ {0,3}#{1,6}(\s|$)")),
    ("rule", re.compile(r"^ {0,3}([-*_])( *\1){2,} *$")),
    ("setext", re.compile(r"^ {0,3}(=+|-+) *$")),
    ("quote", re.compile(r"^ {0,3}>")),
    ("fence", re.compile(r"^ {0,3}(`{3,}|~{3,})")),
    ("html", re.compile(r"^ {0,3}<")),
    ("ordered", re.compile(r"^ {0,3}\d{1,9}[.)](\s|$)")),
    ("bullet", re.compile(r"^ {0,3}[-+*](\s|$)")),
    ("code", re.compile(r"^( {4,}|\t)")),
    ("table", re.compile(r"^ {0,3}\|")),
    ("link definition", re.compile(r"^ {0,3}\[[^\]]*\]:")),
    ("task box", re.compile(r"^ {0,3}\[[ xX]\]")),
]


def _starts(line: str) -> list[str]:
    return [name for name, pattern in _BLOCK if pattern.match(line)]


def _facts(**changes: Any) -> readme.Facts:
    base: dict[str, Any] = {
        "run_id": "r-20261209-abcdef",
        "title": "Scripted app",
        "spec_text": NASTY,
        "target": "web-small",
        "criteria": [
            {"id": "c01", "says": "first\n# not a heading"},
            {"id": "c02", "says": "```\nfence\n```"},
            {"id": "c03", "says": "failed <b>one</b>"},
        ],
        "last_checks": {
            "round": 0,
            "items": [
                {"name": "criterion:c01", "passed": True},
                {"name": "criterion:c02", "passed": True},
                {"name": "criterion:c03", "passed": False},
            ],
        },
        "assumptions": [
            "# x\n---",
            "> quoted",
            "1. numbered",
            "x\n===",
            "<h2>x</h2>",
            "- r",
            "[ ] x",
        ],
        "date": "2026-12-09",
    }
    return readme.Facts(**{**base, **changes})


def test_a4_data_cannot_make_markdown_structure() -> None:
    """A4: exactly the headings of section 1; no rule, list item, quote, fence, HTML, link
    definition or task box from the data; each such spec line escaped; newlines in criteria
    and assumptions are spaces."""
    text = readme.text(_facts())
    lines = text.splitlines()
    assert [line for line in lines if "heading" in _starts(line)] == HEADINGS
    engine_bullets = {"- c01", "- c02"}
    for line in lines:
        kinds = _starts(line)
        if "heading" in kinds:
            continue
        if "bullet" in kinds:
            # the engine's own list lines; what follows `- ` starts nothing
            rest = line[2:]
            assert line[:4] in engine_bullets or line.startswith("- "), line
            assert _starts(rest) == [], line
            continue
        assert kinds == [], line
    # every `<` and `|` of the data is escaped (no HTML, no table, also inside a line)
    assert re.search(r"(?<!\\)<", text) is None
    assert re.search(r"(?<!\\)\|", text) is None
    # the spec lines, escaped as ADR-022 says
    for escaped in [
        "\\# x",
        "\\===",
        "\\---",
        "\\```",
        "\\<h2>x\\</h2>",
        "1\\. x",
        "2\\) y",
        "\\> x",
        "\\+ p",
        "\\* q",
        "\\- r",
        "\\| a \\| b \\|",
        "\\~~~",
        "\\___",
        "indented",
        "\\[x]: https://evil.example",
        "\\[^1]: x",
        "a \\| b",
        ":--- \\| :---",
        "c \\| d",
    ]:
        assert escaped in lines, escaped
    # criteria and assumptions: newlines are spaces, one line each
    assert "- c01: first # not a heading" in lines
    assert "- c02: ``` fence ```" in lines
    assert "c03" not in text
    for line in [
        "- \\# x ---",
        "- \\> quoted",
        "- 1\\. numbered",
        "- x ===",
        "- \\<h2>x\\</h2>",
        "- \\- r",
        "- \\[ ] x",
    ]:
        assert line in lines, line


def test_a4_a_spec_table_is_not_a_table() -> None:
    """A4: a GFM table in the spec (a header row, a delimiter row, a body row) keeps its
    lines, with every `|` escaped; criteria and assumptions escape `|` too."""
    text = readme.text(
        _facts(
            spec_text="a | b\n:--- | :---\nc | d",
            criteria=[{"id": "c01", "says": "x | y"}],
            last_checks={"round": 0, "items": [{"name": "criterion:c01", "passed": True}]},
            assumptions=["p | q\n--- | ---"],
        )
    )
    lines = text.splitlines()
    assert lines[2:5] == ["a \\| b", ":--- \\| :---", "c \\| d"]
    assert "- c01: x \\| y" in lines
    assert "- p \\| q --- \\| ---" in lines
    assert re.search(r"(?<!\\)\|", text) is None


def test_a4_the_title_and_the_request_are_one_line_each() -> None:
    """A4: the title and a follow-up's request are data too: one line, no HTML."""
    text = readme.text(_facts(title="Nice\n## app <i>", kind="fix", request="fix it\n# now <b>"))
    lines = text.splitlines()
    assert lines[0] == "# Nice ## app \\<i>"
    assert [line for line in lines if "heading" in _starts(line)][1:] == HEADINGS[1:]
    assert any("fix it # now \\<b>" in line for line in lines)


@dataclass
class _ReadmeBuilder:
    """The scripted builder, which also writes its own README.md."""

    inner: ScriptedBuilder

    def build(self, req: BuildRequest) -> dict[str, Any]:
        out = self.inner.build(req)
        contained_path(req.workspace, "README.md").write_text("# The builder's own\n")
        return out


def _at_result(h: Harness) -> str:
    """A new idea, its spec approved with every criterion: waiting at the result."""
    run_id = h.engine.start("a todo app")
    pending = (h.engine.view(run_id).pending or {})["spec"]
    answer = {
        "decision": "approve",
        "criteria": [c["id"] for c in pending["criteria"]],
        "overrides": [o["rule_id"] for o in pending.get("overrides") or []],
    }
    assert h.engine.answer(run_id, "spec", answer, "t").waiting_for == "result"
    return run_id


@pytest.fixture
def h(tmp_settings: Settings) -> Iterator[Harness]:
    out = harness(tmp_settings)
    yield out
    out.engine.close()


def test_a5_a_readme_the_builder_wrote_is_replaced(h: Harness) -> None:
    """A5: the builder's README.md is replaced at delivery."""
    h.builder.inner = _ReadmeBuilder(ScriptedBuilder())  # type: ignore[assignment]
    run_id = _at_result(h)
    ws = Path(h.engine.state(run_id).values["workspace"])
    assert (ws / "README.md").read_text() == "# The builder's own\n"
    assert auto_approve(h.engine, run_id).summary.status == "delivered"
    text = git(ws, "show", "HEAD:README.md")
    assert text.startswith("# Scripted app\n")
    assert "The builder's own" not in text
    assert git(ws, "status", "--porcelain") == ""


def test_a5_a_readme_link_to_an_outside_file_is_removed_and_written_fresh(
    h: Harness, tmp_path: Path
) -> None:
    """A5: a README.md that links outside the workspace is removed and written fresh; the
    outside file is unchanged."""
    outside = tmp_path / "outside.md"
    outside.write_text("outside, keep me\n")
    run_id = _at_result(h)
    ws = Path(h.engine.state(run_id).values["workspace"])
    (ws / "README.md").symlink_to(outside)
    assert auto_approve(h.engine, run_id).summary.status == "delivered"
    assert outside.read_text() == "outside, keep me\n"
    assert not (ws / "README.md").is_symlink()
    assert (ws / "README.md").is_file()
    assert (ws / "README.md").read_text().startswith("# Scripted app\n")
    assert git(ws, "ls-files", "-s", "README.md").startswith("100644")


def test_a5_a_readme_folder_is_removed_and_written_fresh(tmp_path: Path) -> None:
    """A5: a README.md that is not a regular file (a folder) is removed first."""
    ws = tmp_path / "ws"
    (ws / "README.md").mkdir(parents=True)
    (ws / "README.md" / "inner.txt").write_text("x")
    readme.write(ws, "# A\n")
    assert (ws / "README.md").read_text() == "# A\n"
    assert oct(os.stat(ws / "README.md").st_mode & 0o777) == "0o644"
