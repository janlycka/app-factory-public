"""M21 R5: the evaluation page and reviewer path link to files."""

import re
from pathlib import Path
from urllib.parse import unquote, urlsplit

import pytest

DOCS = Path(__file__).resolve().parents[2] / "docs"
LINK_DESTINATIONS = re.compile(
    r"(?:\]\(|^ {0,3}\[[^\]\n]+\]:)[ \t]*(<[^>\n]+>|[^\s)]+)", re.MULTILINE
)


@pytest.mark.parametrize(
    ("page", "other_page"),
    [
        ("evals/summary.md", "reviewer-path.md"),
        ("reviewer-path.md", "evals/summary.md"),
    ],
)
def test_evaluation_doc_links(page: str, other_page: str) -> None:
    source = DOCS / page
    assert source.is_file(), f"Missing page: {page}"

    targets = set()
    problems = []
    for destination in LINK_DESTINATIONS.findall(source.read_text(encoding="utf-8")):
        destination = destination.removeprefix("<").removesuffix(">")
        url = urlsplit(destination)
        if url.scheme or url.netloc or url.path.startswith("/"):
            continue

        target = (source.parent / unquote(url.path)).resolve()
        targets.add(target)
        if "#" in destination:
            problems.append(f"{destination}: contains an anchor")
        if not target.is_file():
            problems.append(f"{destination}: does not resolve to a file")

    assert not problems, "\n".join(problems)
    assert DOCS / other_page in targets, f"{page} must link to {other_page}"
