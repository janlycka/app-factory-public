"""What a model call costs (ADR-002 section 7, hard rule 7).

Ported from Senate `src/senate/cost.py` (`Price`, `PRICES`, `SCRIPTED_PREFIX`, `usage_of`,
`reported_cost_of`; `call_cost` merges Senate's `call_cost` and `shown_cost`). Session
summaries (`cost_summary`) are not ported: the run record sums the booked calls.

The cost booked for a call is OpenRouter's own figure when the reply carries one
("reported"); otherwise the reply's token usage times the price table ("estimate"); never
from text length. A call whose cost is not known is `None` with status "unknown", never 0.
Scripted model ids cost 0 with status "scripted".

All functions here are pure.
"""

import math
from collections.abc import Mapping
from dataclasses import dataclass
from types import MappingProxyType
from typing import Any, TypedDict

from langchain_core.messages import AIMessage

from app_factory import config
from app_factory.types import CostStatus


# Ported from Senate src/senate/cost.py (Price).
@dataclass(frozen=True)
class Price:
    """OpenRouter list price of a model, in USD per million tokens."""

    input_usd_per_million: float
    output_usd_per_million: float

    def __post_init__(self) -> None:
        for name in ("input_usd_per_million", "output_usd_per_million"):
            value = getattr(self, name)
            if isinstance(value, bool) or not isinstance(value, int | float):
                raise ValueError(f"{name} must be a number")
            if not math.isfinite(value) or value < 0:
                raise ValueError(f"{name} must be a finite number of 0 or more")


# Ported from Senate src/senate/cost.py (PRICES, PRICES_CHECKED, SCRIPTED_PREFIX).
PRICES: Mapping[str, Price] = MappingProxyType(
    {
        "anthropic/claude-opus-5.5": Price(4.00, 20.00),
        "anthropic/claude-sonnet-5.5": Price(2.00, 10.00),
        "anthropic/claude-haiku-5.5": Price(0.10, 0.50),
        # Direct Anthropic ids (ADR-008 section 4), read 4 December 2026 from Anthropic's
        # model list (cached 3 November).
        "claude-fable-5-2": Price(8.00, 40.00),
        "claude-opus-5-5": Price(4.00, 20.00),
        "claude-sonnet-5-5": Price(2.00, 10.00),
        "claude-haiku-5-5": Price(0.10, 0.50),
    }
)
"""List prices, no discount for cached input (an estimated cached call is over-counted).
Reasoning tokens are part of the output tokens and are not added again."""
LONG_PROMPT_PRICES: Mapping[str, tuple[int, Price]] = MappingProxyType(
    {"claude-haiku-5-5": (100_000, Price(0.50, 2.50))}
)
"""(input-token threshold, price): the rate for the whole call when its input exceeds the
threshold (ADR-008 section 4: Haiku 5.5 above 100K input tokens)."""
PRICES_CHECKED = "2026-11-20"
"""The day `PRICES` was read from OpenRouter's public models list (by Senate)."""
SCRIPTED_PREFIX = "scripted-"
"""Model ids of the scripted model. OpenRouter ids always contain `/`."""


# Ported from Senate src/senate/cost.py (Usage).
class Usage(TypedDict):
    input_tokens: int
    output_tokens: int
    reasoning_tokens: int | None


def _count(value: Any) -> int | None:
    if isinstance(value, bool) or not isinstance(value, int):
        return None
    return value


# Ported from Senate src/senate/cost.py (usage_of).
def usage_of(message: AIMessage) -> Usage | None:
    """The reply's token usage, or None when it is missing.

    None when `usage_metadata` is None, a count is not a whole number, the output count is
    negative, or `input_tokens` is 0 or less: langchain-openai turns a missing count into
    0, which means "usage missing", never "free".
    """
    metadata = message.usage_metadata
    if metadata is None:
        return None
    input_tokens = _count(metadata.get("input_tokens"))
    output_tokens = _count(metadata.get("output_tokens"))
    if input_tokens is None or output_tokens is None:
        return None
    if input_tokens <= 0 or output_tokens < 0:
        return None
    details = metadata.get("output_token_details") or {}
    reasoning = _count(details.get("reasoning"))
    if reasoning is not None and reasoning < 0:
        reasoning = None
    return Usage(input_tokens=input_tokens, output_tokens=output_tokens, reasoning_tokens=reasoning)


# Ported from Senate src/senate/cost.py (reported_cost_of).
def reported_cost_of(message: AIMessage) -> float | None:
    """OpenRouter's own cost for the call, in USD: `response_metadata["token_usage"]["cost"]`
    when it is a finite number of 0 or more, else None."""
    token_usage = message.response_metadata.get("token_usage")
    if not isinstance(token_usage, Mapping):
        return None
    cost = token_usage.get("cost")
    if isinstance(cost, bool) or not isinstance(cost, int | float):
        return None
    if not math.isfinite(cost) or cost < 0:
        return None
    return float(cost)


# Adapted from Senate src/senate/cost.py (call_cost).
def estimate_of(
    usage: Usage | None, model_id: str, prices: Mapping[str, Price] = PRICES
) -> float | None:
    """The price-table estimate of one call in USD, or None without usage or a price."""
    if usage is None:
        return None
    price = prices.get(model_id)
    if price is None:
        return None
    long_prompt = LONG_PROMPT_PRICES.get(model_id)
    if long_prompt is not None and usage["input_tokens"] > long_prompt[0]:
        price = long_prompt[1]
    total = (
        usage["input_tokens"] * price.input_usd_per_million
        + usage["output_tokens"] * price.output_usd_per_million
    )
    return total / 1_000_000


# Adapted from Senate src/senate/cost.py (call_cost and shown_cost).
def call_cost(
    model_id: str, reply: AIMessage | None, prices: Mapping[str, Price] = PRICES
) -> tuple[float | None, CostStatus]:
    """The cost booked for one call and its status.

    A scripted id costs (0.0, "scripted"); else the provider's own figure, "reported"; else
    the table estimate from the reply's usage, "estimate"; else (None, "unknown"), also when
    there is no reply (a call that ran out of time or failed may still have been paid).
    """
    if model_id.startswith(SCRIPTED_PREFIX):
        return 0.0, "scripted"
    if reply is None:
        return None, "unknown"
    reported = reported_cost_of(reply)
    if reported is not None:
        return reported, "reported"
    estimate = estimate_of(usage_of(reply), model_id, prices)
    if estimate is not None:
        return estimate, "estimate"
    return None, "unknown"


def call_cost_at(
    base_url: str | None,
    model_id: str,
    reply: AIMessage | None,
    prices: Mapping[str, Price] = PRICES,
    *,
    local: bool = False,
) -> tuple[float | None, CostStatus]:
    """The cost of one call, decided by the URL the call used (ADR-004 10.3, 10.13).

    No URL (the scripted model) or OpenRouter: `call_cost`. A custom server on a local host,
    or one marked local by `FACTORY_MODEL_LOCAL=1` (`local`, M24 C1): (0.0, "local"), also
    without a reply. A custom server anywhere else: (None, "unknown"), whatever its reply
    says (a remote server reporting 0 must not dodge the cap). `local` never changes the
    vendors' booking.

    The Anthropic and OpenAI hosts (ADR-008 section 4): the table estimate from the reply's
    usage, else (None, "unknown"); never "local", never a reported figure."""
    if base_url is not None and (config.is_anthropic(base_url) or config.is_openai(base_url)):
        estimate = None if reply is None else estimate_of(usage_of(reply), model_id, prices)
        return (estimate, "estimate") if estimate is not None else (None, "unknown")
    if base_url is None or config.is_openrouter(base_url):
        return call_cost(model_id, reply, prices)
    if local or config.is_local_url(base_url):
        return 0.0, "local"
    return None, "unknown"
