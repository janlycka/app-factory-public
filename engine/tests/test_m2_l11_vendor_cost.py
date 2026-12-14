"""L11 (ADR-008 section 4): cost on the Anthropic and OpenAI hosts is the price-table
estimate from the reply's usage, Haiku 5.5's long-prompt rate above 100K input tokens;
`unknown` for an id not in the table; never `local`, never a reported 0. Pure."""

import pytest
from langchain_core.messages import AIMessage

from app_factory import cost

ANTHROPIC = "https://api.anthropic.com"
OPENAI = "https://api.openai.com/v1"


def _reply(input_tokens: int, output_tokens: int, reported: float | None = None) -> AIMessage:
    meta = {"token_usage": {"cost": reported}} if reported is not None else {}
    return AIMessage(
        content="ok",
        usage_metadata={
            "input_tokens": input_tokens,
            "output_tokens": output_tokens,
            "total_tokens": input_tokens + output_tokens,
        },
        response_metadata=meta,
    )


@pytest.mark.parametrize(
    ("model", "inp", "out"),
    [
        ("claude-fable-5-2", 8.00, 40.00),
        ("claude-opus-5-5", 4.00, 20.00),
        ("claude-sonnet-5-5", 2.00, 10.00),
        ("claude-haiku-5-5", 0.10, 0.50),
    ],
)
def test_the_four_anthropic_ids_are_estimated(model: str, inp: float, out: float) -> None:
    usage, status = cost.call_cost_at(ANTHROPIC, model, _reply(50_000, 1_000_000))
    assert status == "estimate"
    assert usage == pytest.approx(50_000 * inp / 1e6 + out)
    assert cost.PRICES[model] == cost.Price(inp, out)


def test_haiku_long_prompt_rate_above_100k_input_tokens() -> None:
    at_limit, _ = cost.call_cost_at(ANTHROPIC, "claude-haiku-5-5", _reply(100_000, 10_000))
    assert at_limit == pytest.approx((100_000 * 0.10 + 10_000 * 0.50) / 1e6)
    above, status = cost.call_cost_at(ANTHROPIC, "claude-haiku-5-5", _reply(100_001, 10_000))
    assert status == "estimate"
    assert above == pytest.approx((100_001 * 0.50 + 10_000 * 2.50) / 1e6)


def test_other_models_have_no_long_prompt_rate() -> None:
    usage, _ = cost.call_cost_at(ANTHROPIC, "claude-opus-5-5", _reply(200_000, 0))
    assert usage == pytest.approx(200_000 * 4.00 / 1e6)


def test_an_openai_model_is_unknown() -> None:
    assert cost.call_cost_at(OPENAI, "gpt-5.5", _reply(1000, 100)) == (None, "unknown")


def test_an_anthropic_id_not_in_the_table_is_unknown() -> None:
    assert cost.call_cost_at(ANTHROPIC, "claude-new-9", _reply(1000, 100)) == (None, "unknown")


@pytest.mark.parametrize("url", [ANTHROPIC, OPENAI])
def test_never_local_and_never_a_reported_zero(url: str) -> None:
    assert cost.call_cost_at(url, "claude-opus-5-5", None) == (None, "unknown")
    assert cost.call_cost_at(url, "gpt-x", _reply(1000, 10, reported=0.0)) == (None, "unknown")
    usage, status = cost.call_cost_at(url, "claude-opus-5-5", _reply(1000, 10, reported=0.0))
    assert status == "estimate" and usage is not None and usage > 0
    assert cost.call_cost_at(url, "scripted-x", _reply(1000, 10)) == (None, "unknown")
