"""M15 K3: ADR-016 records the round and quotes the sentence as it stands in prompts.py."""

from pathlib import Path

from test_m15_k1_builder_line import SENTENCE, _flat

ADR = Path(__file__).resolve().parents[2] / "docs/decisions/ADR-016-evaluation-c-v2.md"


def test_adr_quotes_the_sentence() -> None:
    text = ADR.read_text(encoding="utf-8")
    head = "Round 1 (prompt change): the criteria win"
    assert head in text
    section = text.split(head, 1)[1].replace("\n> ", "\n")  # the quote's markers
    assert SENTENCE in _flat(section)
