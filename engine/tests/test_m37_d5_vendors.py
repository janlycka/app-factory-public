"""M37 D5 (docs/milestones/M37.criteria.md): `GET /metrics` gains `vendor_tokens_7d`, the
week's tokens split by vendor from each booked call's model name: Claude (`claude…`,
`anthropic/…`), Codex (`gpt…`, `o1…`/`o3…`/`o4…`, `codex…`, `openai/…`), Grok (`grok…`,
`x-ai/…`), Own (anything else). The week is the window of the other week metrics."""

from __future__ import annotations

from collections.abc import Iterator
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest

from app_factory import dashboard
from app_factory.caps import Caps
from app_factory.record import Record, open_record
from app_factory.rulebook import Rulebook
from app_factory.types import ModelCallRecord

NOW = datetime(2026, 12, 13, 12, 0, tzinfo=UTC)
RUN = "r-20261213-aaaaaa"


@dataclass
class Fake:
    record: Record
    rulebook: Rulebook


@pytest.fixture
def eng(tmp_path: Path) -> Iterator[Fake]:
    rec = open_record(tmp_path / "record.sqlite", clock=lambda: NOW)
    rec.create_run(RUN, "a todo app", Caps())
    yield Fake(rec, Rulebook.open(tmp_path / "rulebook", rec))
    rec.close()


def _call(eng: Fake, model: str, ago: timedelta, tokens: tuple[int | None, int | None]) -> None:
    eng.record.sink(RUN, "build", 0, 0).book(
        ModelCallRecord(
            role="builder",
            model_id=model,
            at=NOW - ago,
            duration_ms=10,
            outcome="ok",
            input_tokens=tokens[0],
            output_tokens=tokens[1],
            cost_usd=None,
            cost_status="unknown",
        )
    )


@pytest.mark.parametrize(
    ("model", "vendor"),
    [
        ("claude-opus-5-5", "claude"),
        ("Claude-Haiku-5-5", "claude"),
        ("anthropic/claude-sonnet-5.5", "claude"),
        ("gpt-6-luna", "codex"),
        ("o1-mini", "codex"),
        ("o3", "codex"),
        ("o4-mini-high", "codex"),
        ("codex-mini-latest", "codex"),
        ("openai/gpt-oss-120b", "codex"),
        ("grok-4", "grok"),
        ("x-ai/grok-code-fast", "grok"),
        ("qwen3-coder-30b", "own"),
        ("scripted", "own"),
        ("", "own"),
        ("o2-local", "own"),
    ],
)
def test_vendor_of_a_model_name(model: str, vendor: str) -> None:
    assert dashboard.vendor_of(model) == vendor


def test_no_calls_gives_every_vendor_zero(eng: Fake) -> None:
    m = dashboard.metrics(eng, now=NOW)
    assert m["vendor_tokens_7d"] == {"claude": 0, "codex": 0, "grok": 0, "own": 0}


def test_the_weeks_tokens_split_by_vendor(eng: Fake) -> None:
    day = timedelta(days=1)
    _call(eng, "claude-opus-5-5", timedelta(minutes=1), (1000, 200))
    _call(eng, "anthropic/claude-haiku-5.5", day, (300, None))
    _call(eng, "gpt-6-luna", 2 * day, (500, 50))
    _call(eng, "x-ai/grok-4", 3 * day, (40, 2))
    _call(eng, "qwen3-coder", 6 * day, (7000, 700))
    _call(eng, "claude-opus-5-5", 8 * day, (99999, 1))  # older than the week: left out
    _call(eng, "gpt-6-luna", timedelta(hours=1), (None, None))  # no tokens reported: 0
    m = dashboard.metrics(eng, now=NOW)
    vendors = m["vendor_tokens_7d"]
    assert vendors == {"claude": 1500, "codex": 550, "grok": 42, "own": 7700}
    # The split adds up to the week's tokens.
    assert sum(vendors.values()) == m["tokens_7d"]
