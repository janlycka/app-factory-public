"""R1 (ADR-017, ledger L9): the README's "Three ways to build" section has the three
tiers, with the wording kept accurate: the native builder still calls a model and is free
of outside services only with a local model server; OpenCode is open source but its model
calls cost money unless local; Claude Code (with Codex and Grok, which have no adapter) is
the frontier tier, on the user's subscription. It says hard rules 2 and 3 do not hold
inside an outside builder and that App Factory checks its result, not its steps. Nothing
says the outside builders are planned or not built; their live checks are marked as not
yet run. The README keeps its one mermaid block; `docs/opencode.md` says the adapter is
built.

The README was rewritten from Jan's draft after the criterion was written: it has no
"OpenCode section" or "Status line" any more. The status is the tier table's Status
column, and the OpenCode setup is `docs/opencode.md` (assumption, in the task's report)."""

import re
from pathlib import Path

from app_factory import outside_builder

REPO = Path(__file__).resolve().parents[2]
README = REPO / "README.md"


def _section(text: str, heading: str) -> str:
    start = text.index(f"## {heading}\n")
    end = text.find("\n## ", start + 1)
    return text[start : end if end != -1 else len(text)]


def _rows(section: str) -> dict[str, list[str]]:
    """The tier table: `{tier name: cells}`."""
    out: dict[str, list[str]] = {}
    for line in section.splitlines():
        m = re.match(r"\|\s*\*\*(.+?)\*\*\s*\|(.*)\|\s*$", line)
        if m:
            out[m.group(1)] = [c.strip() for c in m.group(2).split("|")]
    return out


def test_three_tiers_with_accurate_wording() -> None:
    section = _section(README.read_text(encoding="utf-8"), "Three ways to build")
    rows = _rows(section)
    assert list(rows) == ["Built in", "Open source", "Frontier"]
    native = " ".join(rows["Built in"])
    assert "still calls a model" in native
    assert "nothing goes to an outside service" in native
    assert "your own computer" in native  # only with a local model server
    assert "costs money" in native  # and a hosted one is paid
    assert rows["Built in"][-1] == "Works"

    opencode = " ".join(rows["Open source"])
    assert "OpenCode" in opencode and "open-source" in opencode
    assert "cost money, unless the model runs on your own server" in opencode

    frontier = " ".join(rows["Frontier"])
    assert "Claude Code" in frontier and "subscription" in frontier
    assert "Codex" in frontier and "Grok" in frontier and "no adapter" in frontier

    # OpenCode was checked live on 7 December (evaluation C v2, set 20261207-0303); the
    # status names where it was run. Claude Code passed a live smoke on 7 December
    # (set 20261207-0854, regression.md); its full set is pending (M21 R6).
    opencode_status = rows["Open source"][-1]
    assert "Works on a local model server" in opencode_status
    assert "Live check: not yet run" not in opencode_status
    frontier_status = rows["Frontier"][-1]
    assert "live smoke test on 7 December" in frontier_status
    assert "full evaluation is pending" in frontier_status
    assert "planned" not in section.casefold() and "not built" not in section.casefold()


def test_the_limits_stand_next_to_the_claim() -> None:
    section = _section(README.read_text(encoding="utf-8"), "Three ways to build")
    assert "hard rules (2 and 3) do not hold inside it" in section
    assert "App Factory checks its result, not its steps" in section
    # the warning shown at the approval says the same, in the same words
    assert outside_builder.WARNING.startswith("This builder uses its own tools;")
    assert "small web tools only" in section
    assert "docs/opencode.md" in section


def test_no_framework_names_outside_for_the_reviewer() -> None:
    text = README.read_text(encoding="utf-8")
    before = text[: text.index("## For the reviewer")]
    for name in ("LangGraph", "LangChain", "FastAPI", "Playwright"):
        assert name not in before


def test_the_rest_of_the_readme_no_longer_calls_outside_builders_planned() -> None:
    text = README.read_text(encoding="utf-8")
    assert "outside builders planned" not in text
    assert "need an outside builder, which is planned" not in text
    assert "ADR-017" in _section(text, "For the reviewer")
    assert len(re.findall(r"```mermaid\n", text)) == 1


def test_opencode_doc_says_built() -> None:
    doc = (REPO / "docs" / "opencode.md").read_text(encoding="utf-8")
    assert "Status: built" in doc and "Status: planned" not in doc
    section = _section(doc, "3. What App Factory does and does not do")
    # the settings it passes are the adapter's own
    for key, value in outside_builder.PERMISSIONS.items():
        assert f'"{key}": "{value}"' in section
    assert (
        "opencode run --standalone --format json --archived --auto --file <message file>"
        f' "{outside_builder.FILE_PROMPT}"' in section
    )  # F3: the message in a file, never on argv
    assert "OPENCODE_DISABLE_PROJECT_CONFIG=1" in section
    assert "FACTORY_OPENCODE_PROVIDER" in section and "FACTORY_OPENCODE_BIN" in section
