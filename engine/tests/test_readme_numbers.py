"""Final pass 3.4: the README's evaluation numbers keep their sources.

Every number in the README's section "What the tests say" must appear on a line of the
"NUMBERS CHECKED" comment block at the README's end, and that line must name a set id.
Every set id in the block must be part of a file name under `docs/evals/` (committed
write-ups), so a clean clone can check it. The test does not re-derive the numbers; it only
stops a number from appearing without a source.
"""

import re
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
README = REPO / "README.md"
EVALS = REPO / "docs" / "evals"

SECTION = "What the tests say"
BLOCK_START = "<!-- NUMBERS CHECKED"

# A number standing on its own: "78%", "94,591", "5.5", "2026". Digits inside a word or an
# id ("text-embedding-3-small", "20261205-1650") are not numbers of the text.
NUMBER = re.compile(r"(?<![\w.,/@-])\d+(?:[.,]\d+)*%?(?![\w@-])")
# A set id: "20261205-1650" with an optional "-full-3d89c162" tail.
SET_ID = re.compile(r"\b(20\d{6}-\d{4})(?:-[a-z0-9]+-[0-9a-f]{8})?\b")


def _section(text: str, heading: str) -> str:
    start = text.index(f"## {heading}\n")
    end = text.find("\n## ", start + 1)
    return text[start : end if end != -1 else len(text)]


def _block(text: str) -> str:
    start = text.index(BLOCK_START)
    return text[start : text.index("-->", start)]


def numbers(text: str) -> set[str]:
    return {m.group(0).rstrip(".,") for m in NUMBER.finditer(text)}


def unsourced(section: str, block: str) -> list[str]:
    """Numbers of `section` that no block line with a set id carries."""
    sourced: set[str] = set()
    for line in block.splitlines():
        if SET_ID.search(line):
            sourced |= numbers(line)
    return sorted(numbers(section) - sourced)


def set_ids(block: str) -> set[str]:
    return {m.group(0) for m in SET_ID.finditer(block)}


def missing_sets(ids: set[str], names: list[str]) -> list[str]:
    return sorted(i for i in ids if not any(i in n for n in names))


def test_every_number_in_the_section_has_a_sourced_line() -> None:
    text = README.read_text(encoding="utf-8")
    section = _section(text, SECTION)
    assert numbers(section), "the section has no numbers: wrong heading?"
    assert unsourced(section, _block(text)) == []


def test_every_set_id_in_the_block_is_a_committed_write_up() -> None:
    block = _block(README.read_text(encoding="utf-8"))
    ids = set_ids(block)
    assert ids, "the block names no set id"
    names = [p.name for p in EVALS.iterdir()]
    assert missing_sets(ids, names) == []


def test_a_planted_number_is_caught() -> None:
    block = "- 61% / 14: rows 20261205-1650-full-3d89c162\n- a line without an id: 77%\n"
    assert unsourced("It got 61% right, 14 wrong, and 77% of the rest.", block) == ["77%"]
    assert unsourced("Haiku 5.5 on 5 December.", "- Haiku 5.5, 5 December: 20261205-1650") == []


def test_an_unknown_set_id_is_caught() -> None:
    names = ["B-20261205-1650-full-3d89c162.md"]
    assert missing_sets({"20261205-1650-full-3d89c162", "20991231-0000"}, names) == [
        "20991231-0000"
    ]


def test_digits_inside_names_are_not_numbers() -> None:
    assert numbers("text-embedding-3-small and set 20261205-1650 and hit@3") == set()
    assert numbers("94,591 against 56,317 tokens (100%), 1.7 times.") == {
        "94,591",
        "56,317",
        "100%",
        "1.7",
    }
