"""The README in every delivered app (ADR-022 section 1, ledger L16).

`text` builds `README.md` from facts the run already holds (`Facts`, gathered by
`nodes.readme_facts`): no model call and no clock, so a resumed deliver writes the same
bytes. `write` puts it into the app's folder with `flutter_target.write_file`: never
following a link, inside the workspace (hard rule 2); whatever stood at `README.md` (the
builder's file, a link, a folder) is removed first.

Spec, criteria, assumption, title and request text are data (hard rule 6): control
characters go, newlines in one-line items become spaces, every `<` and `|` is escaped
(no inline HTML, no table), and a line that would start a Markdown block gets a `\\`
before its first character (before the `.` or `)` after leading digits), so no data line
can start a heading, a rule, a list, a quote, a code fence, a table, a link reference
definition or HTML.
"""

import re
import unicodedata
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from app_factory import criteria, flutter_target

NAME = "README.md"
PARAGRAPH_CHARS = 600
"""The spec paragraph's limit, the ellipsis included."""
START_WEB = "Open `index.html` in a browser. Nothing to install."
START_FLUTTER = (
    "A Flutter app for Android. Build it with `flutter build apk --debug` and install it"
    " with `adb install -r build/app/outputs/flutter-apk/app-debug.apk`, or press Install in"
    " App Factory's result approval."
)
FLUTTER = "flutter-android"

_MARKERS = frozenset("#=-+*><|~`_[")
"""A line starting with one of these gets a `\\` before it. ADR-022 names all but `_`
and `[`: `___` alone on a line is a rule too, and `[x]: <url>` is a link reference
definition (the line disappears) or, after `- `, `[ ]` a task box (M19 review)."""
_NUMBERED = re.compile(r"^(\d+)([.)])")


@dataclass(frozen=True)
class Facts:
    """What the README is made of. `last_checks`: the run's last checks result
    (`checks[-1]`, with `round` and `items`), None when none ran. `date`: the run's
    `created_at` as an ISO date ("" when the record has none). `kind`: `new`, `feature`
    or `fix`; `request` only for a follow-up."""

    run_id: str
    title: str
    spec_text: str
    target: str
    criteria: list[dict[str, Any]] = field(default_factory=list)
    last_checks: dict[str, Any] | None = None
    assumptions: list[str] = field(default_factory=list)
    date: str = ""
    kind: str = "new"
    request: str = ""


def _clean(text: str) -> str:
    """Control and format characters removed; newlines and tabs kept as whitespace."""
    return "".join(
        ch if ch in "\n\t" or unicodedata.category(ch)[0] != "C" else ""
        for ch in str(text).replace("\r\n", "\n").replace("\r", "\n")
    )


def _inline(text: str) -> str:
    """Every `<` and `|` escaped: no HTML and no table cell, anywhere in a line (M19
    review: a header row and a `:--- | :---` row make a GFM table)."""
    return text.replace("<", "\\<").replace("|", "\\|")


def _escape_start(line: str) -> str:
    """`line` with leading whitespace dropped, every `<` and `|` escaped, and a `\\`
    before a first character that would start a Markdown block."""
    line = _inline(line.lstrip())
    if not line:
        return line
    numbered = _NUMBERED.match(line)
    if numbered:
        return numbered.group(1) + "\\" + line[len(numbered.group(1)) :]
    if line[0] in _MARKERS:
        return "\\" + line
    return line


def one_line(text: str, *, start: bool = True) -> str:
    """Data as one plain line: newlines and runs of whitespace become one space, every `<`
    and `|` escaped. `start`: the line starts a block (an assumption's list item, the title), so
    its first character is escaped too; not after an engine prefix such as `- c01: `."""
    flat = " ".join(_clean(text).split())
    return _escape_start(flat) if start else _inline(flat)


def _cut(text: str, limit: int) -> str:
    if len(text) <= limit:
        return text
    head = text[: limit - 1]
    space = max(head.rfind(" "), head.rfind("\n"))
    if space > 0:
        head = head[:space]
    return head.rstrip() + "…"


def paragraph(spec_text: str) -> str:
    """The spec's first paragraph (up to the first blank line), at most `PARAGRAPH_CHARS`
    characters cut at a word with `…`, each line escaped."""
    text = _clean(spec_text).replace("\t", " ").strip("\n")
    first: list[str] = []
    for line in text.split("\n"):
        if not line.strip():
            if first:
                break
            continue
        first.append(line.strip())
    cut = _cut("\n".join(first), PARAGRAPH_CHARS)
    return "\n".join(_escape_start(line) for line in cut.split("\n") if line.strip())


def _checked(f: Facts) -> list[str]:
    if f.last_checks is None:
        return ["No checks ran."]
    results = criteria.results(list(f.last_checks.get("items") or []))
    lines: list[str] = []
    failed = 0
    for c in f.criteria:
        cid = str(c.get("id", ""))
        if results.get(cid) is True:
            says = one_line(str(c.get("says", "")), start=False)
            lines.append(f"- {one_line(cid, start=False)}: {says}")
        else:
            failed += 1
    if not f.criteria:
        lines.append("No criteria were set.")
    if failed:
        lines += ["", f"Not passed at the last checks: {failed}."]
    return lines


def text(f: Facts) -> str:
    """The README (ADR-022 section 1), in order: title, paragraph, how to start it, what
    was checked, what was assumed (only when there is something), made by App Factory."""
    out = [f"# {one_line(f.title) or 'App'}", ""]
    para = paragraph(f.spec_text)
    if para:
        out += [para, ""]
    out += ["## How to start it", "", START_FLUTTER if f.target == FLUTTER else START_WEB, ""]
    out += ["## What was checked", "", *_checked(f), ""]
    assumed = [one_line(a) for a in f.assumptions]
    assumed = [a for a in assumed if a]
    if assumed:
        out += ["## What was assumed", "", *[f"- {a}" for a in assumed], ""]
    made = [f"- Run: {f.run_id}"]
    if f.date:
        made.append(f"- Date: {f.date}")
    if f.last_checks is not None:
        made.append(f"- Last checks: round {int(f.last_checks.get('round') or 0)}")
    if f.kind in ("feature", "fix"):
        made.append(f"- Follow-up ({f.kind}): {one_line(f.request, start=False)}")
    made.append(f"- The spec and the full record are in App Factory, run {f.run_id}.")
    out += ["## Made by App Factory", "", *made]
    return "\n".join(out) + "\n"


def write(ws: Path, content: str) -> None:
    """`README.md` in the app's folder `ws`: whatever stands there (a file, a link, a
    folder) is removed first, never followed; the new file is written with mode 0644."""
    flutter_target.write_file(ws, NAME, content)
