"""cost.py: prices, usage, the provider's own cost and `call_cost` (hard rule 7).
Adapted from Senate tests/test_cost_functions.py."""

import math

import pytest
from langchain_core.messages import AIMessage
from langchain_core.messages.ai import UsageMetadata

from app_factory.cost import (
    PRICES,
    SCRIPTED_PREFIX,
    Price,
    call_cost,
    estimate_of,
    reported_cost_of,
    usage_of,
)
from app_factory.scripted import say, with_usage

HAIKU = "anthropic/claude-haiku-5.5"


def test_prices_are_the_claude_5_5_list_prices() -> None:
    assert PRICES["anthropic/claude-opus-5.5"] == Price(4.00, 20.00)
    assert PRICES["anthropic/claude-sonnet-5.5"] == Price(2.00, 10.00)
    assert PRICES[HAIKU] == Price(0.10, 0.50)
    # OpenRouter ids contain "/"; the direct Anthropic ids (ADR-008) start with "claude-".
    assert all("/" in m or m.startswith("claude-") for m in PRICES)
    assert not any(m.startswith(SCRIPTED_PREFIX) for m in PRICES)
    assert SCRIPTED_PREFIX == "scripted-"


@pytest.mark.parametrize("bad", [-1.0, math.inf, math.nan, True])
def test_price_refuses_bad_numbers(bad: float) -> None:
    with pytest.raises(ValueError, match="input_usd_per_million"):
        Price(bad, 1.0)


def test_usage_of_reads_usage_metadata() -> None:
    usage = usage_of(with_usage(say("x"), 1000, 200, reasoning_tokens=50))
    assert usage == {"input_tokens": 1000, "output_tokens": 200, "reasoning_tokens": 50}


def test_usage_of_is_none_when_missing_or_zero_input() -> None:
    assert usage_of(say("x")) is None
    zero = say("x")
    zero.usage_metadata = UsageMetadata(input_tokens=0, output_tokens=0, total_tokens=0)
    assert usage_of(zero) is None


def test_reported_cost_of_reads_openrouters_cost() -> None:
    assert reported_cost_of(with_usage(say("x"), 10, 5, reported_cost_usd=0.0123)) == 0.0123
    assert reported_cost_of(with_usage(say("x"), 10, 5)) is None
    assert reported_cost_of(say("x")) is None
    bad = AIMessage(content="x", response_metadata={"token_usage": {"cost": -1}})
    assert reported_cost_of(bad) is None
    flag = AIMessage(content="x", response_metadata={"token_usage": {"cost": True}})
    assert reported_cost_of(flag) is None


def test_estimate_of_uses_the_table() -> None:
    usage = usage_of(with_usage(say("x"), 1_000_000, 1_000_000))
    assert estimate_of(usage, HAIKU) == pytest.approx(0.60)
    assert estimate_of(usage, "someone/unpriced") is None
    assert estimate_of(None, HAIKU) is None


def test_call_cost_scripted_costs_zero_even_with_usage() -> None:
    reply = with_usage(say("x"), 1000, 100, reported_cost_usd=5.0)
    assert call_cost("scripted-light", reply) == (0.0, "scripted")
    assert call_cost("scripted-heavy", None) == (0.0, "scripted")


def test_call_cost_prefers_the_reported_cost() -> None:
    reply = with_usage(say("x"), 1000, 100, reported_cost_usd=0.5)
    assert call_cost(HAIKU, reply) == (0.5, "reported")
    assert call_cost("someone/unpriced", reply) == (0.5, "reported")


def test_call_cost_estimates_from_usage() -> None:
    cost, status = call_cost(HAIKU, with_usage(say("x"), 1000, 200))
    assert status == "estimate"
    assert cost == pytest.approx((1000 * 0.10 + 200 * 0.50) / 1_000_000)


@pytest.mark.parametrize(
    ("model_id", "reply"),
    [
        (HAIKU, say("no usage")),
        (HAIKU, None),
        ("someone/unpriced", with_usage(say("x"), 1000, 200)),
        ("", say("x")),
    ],
)
def test_call_cost_unknown_is_none_never_zero(model_id: str, reply: AIMessage | None) -> None:
    assert call_cost(model_id, reply) == (None, "unknown")
