"""M15 K2: both builder wirings use the new prompt, and evaluation C's prompt hash moved."""

from app_factory import eval_c, plugs, prompts
from app_factory.builder import BuiltinBuilder

HAIKU_BASELINE_PROMPT = "a52934aa"  # set 20261206-1544-full-5895eac9


def test_evaluation_c_builder_uses_the_prompt() -> None:
    assert eval_c.default_builder().system_prompt == prompts.BUILDER_SYSTEM
    assert eval_c.default_builder(trust_done=True).system_prompt == prompts.BUILDER_SYSTEM


def test_product_builder_uses_the_prompt() -> None:
    builder = plugs.live_plugs().builder
    assert isinstance(builder, BuiltinBuilder)
    assert builder.system_prompt == prompts.BUILDER_SYSTEM


def test_prompt_hash_differs_from_the_baseline() -> None:
    assert not eval_c.prompt_hash().startswith(HAIKU_BASELINE_PROMPT)
