"""scripted.py: the scripted model provider. Adapted from Senate tests/test_fake_model.py."""

import pytest
from langchain_core.language_models import BaseChatModel
from langchain_core.messages import AIMessage, HumanMessage
from langchain_core.tools import tool
from pydantic import BaseModel

from app_factory.errors import ScriptError, ScriptExhaustedError
from app_factory.models import ModelProvider
from app_factory.scripted import (
    ScriptedModels,
    call,
    calls,
    say,
    structured,
    with_usage,
)


@tool
def add(a: int, b: int) -> str:
    """Add two whole numbers."""
    return str(a + b)


class Plan(BaseModel):
    steps: list[str]


def test_scripted_models_is_a_provider_of_real_chat_models() -> None:
    provider: ModelProvider = ScriptedModels()
    model = provider("shape", "light")
    assert isinstance(model, BaseChatModel)
    assert getattr(model, "model_name", None) == "scripted-light"


def test_model_ids_override_per_role() -> None:
    models = ScriptedModels(model_ids={"review": "anthropic/claude-haiku-5.5"})
    assert getattr(models("review", "heavy"), "model_name", None) == "anthropic/claude-haiku-5.5"
    assert getattr(models("shape", "heavy"), "model_name", None) == "scripted-heavy"
    with pytest.raises(ValueError, match="review"):
        ScriptedModels(model_ids={"review": " "})


def test_reply_helpers() -> None:
    assert say("hi").content == "hi" and say("hi").tool_calls == []
    (one,) = call("add", {"a": 1, "b": 2}).tool_calls
    assert (one["name"], one["args"]) == ("add", {"a": 1, "b": 2})
    assert [c["name"] for c in calls(("add", {}), ("x", {})).tool_calls] == ["add", "x"]
    (plan,) = structured(Plan, {"steps": ["a"]}).tool_calls
    assert (plan["name"], plan["args"]) == ("Plan", {"steps": ["a"]})
    assert structured("Other", {}).tool_calls[0]["name"] == "Other"


def test_with_usage_shapes_a_live_reply() -> None:
    reply = with_usage(say("x"), 10, 5, reported_cost_usd=0.01)
    assert reply.usage_metadata is not None
    assert reply.usage_metadata["input_tokens"] == 10
    assert reply.response_metadata["token_usage"]["cost"] == 0.01


def test_replies_are_keyed_by_role_and_not_consumed() -> None:
    script = {"shape": say("same"), "learner": say("other")}
    models = ScriptedModels(script)
    first = [models("shape", "light").invoke([HumanMessage("a")]) for _ in range(3)]
    assert [r.content for r in first] == ["same"] * 3
    assert models("learner", "light").invoke([HumanMessage("a")]).content == "other"
    # A new provider (as in a new process after a kill) gives the same reply for the role.
    again = ScriptedModels(script)
    assert again("shape", "light").invoke([HumanMessage("a")]).content == "same"
    assert [c.role for c in models.calls] == ["shape", "shape", "shape", "learner"]


def test_a_missing_role_raises_script_exhausted_and_is_recorded() -> None:
    models = ScriptedModels({"shape": say("x")})
    with pytest.raises(ScriptExhaustedError, match="reviewer:r0"):
        models("reviewer:r0", "heavy").invoke([HumanMessage("a")])
    assert [c.role for c in models.calls_for("reviewer:r0")] == ["reviewer:r0"]


def test_callable_reply_is_called_at_each_call() -> None:
    count = iter(range(10))

    def counting() -> AIMessage:
        return say(f"n{next(count)}")

    models = ScriptedModels({"builder:r0": counting})
    model = models("builder:r0", "builder")
    assert [model.invoke([HumanMessage("a")]).content for _ in range(2)] == ["n0", "n1"]


def test_bind_tools_reaches_the_model_and_tool_calls_get_fresh_ids() -> None:
    models = ScriptedModels({"builder:r0": call("add", {"a": 1, "b": 2})})
    bound = models("builder:r0", "builder").bind_tools([add])
    one = bound.invoke([HumanMessage("a")])
    two = bound.invoke([HumanMessage("a")])
    assert isinstance(one, AIMessage) and isinstance(two, AIMessage)
    assert one.tool_calls[0]["id"] != two.tool_calls[0]["id"]
    (recorded, _) = models.calls
    assert recorded.tools == ("add",)
    assert recorded.messages == (HumanMessage("a"),)
    assert recorded.model_id == "scripted-builder"


def test_calling_an_unbound_tool_is_a_script_error() -> None:
    models = ScriptedModels({"builder:r0": call("rm", {})})
    with pytest.raises(ScriptError, match="rm"):
        models("builder:r0", "builder").bind_tools([add]).invoke([HumanMessage("a")])


def test_with_structured_output_uses_the_base_tool_calling_path() -> None:
    models = ScriptedModels({"plan": structured(Plan, {"steps": ["one", "two"]})})
    runnable = models("plan", "heavy").with_structured_output(Plan, method="function_calling")
    assert runnable.invoke([HumanMessage("a")]) == Plan(steps=["one", "two"])
    assert models.calls[0].tools == ("Plan",)


def test_the_scripted_reply_is_not_mutated_by_a_call() -> None:
    reply = call("add", {"a": 1, "b": 2})
    models = ScriptedModels({"builder:r0": reply})
    models("builder:r0", "builder").bind_tools([add]).invoke([HumanMessage("a")])
    assert reply.tool_calls[0]["id"] == "scripted"
