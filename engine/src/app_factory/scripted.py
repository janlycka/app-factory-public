"""The scripted model provider for offline runs and tests (ADR-002 section 7).

Ported from Senate `src/senate/graph/fake.py`, with one change: replies are keyed by role
and **not consumed**. The role names the round (`shape`, `builder:r0`, `reviewer:r1`,
`learner`), so a new process after a kill gets the same reply for the same role; a queue
would restart and shift the script. A reply may be a callable, called at each call inside
the deadline thread, so a test can make a reply that blocks, raises or changes over time.

The chat model handed out is a real `BaseChatModel`: `bind_tools` builds the same OpenAI tool
schemas a live model is sent, the bound tools reach `_generate` the way they reach a live
client, and `with_structured_output` runs the base class's own tool-calling path. Every call
is recorded with the messages, the bound tool names and whether it ran under the deadline.

Each chat model carries a `model_name` like a live client: `scripted-<slot>` by default, so
the call costs 0 with status "scripted". A test that needs a priced or unpriced call passes
`model_ids` (per role), and `with_usage` gives a reply the usage and cost a live reply
carries.
"""

import hashlib
import itertools
import math
import re
import threading
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass, field
from types import SimpleNamespace
from typing import Any

from langchain_core.callbacks import CallbackManagerForLLMRun
from langchain_core.language_models import BaseChatModel, LanguageModelInput
from langchain_core.messages import AIMessage, BaseMessage, ToolCall
from langchain_core.messages.ai import OutputTokenDetails, UsageMetadata
from langchain_core.outputs import ChatGeneration, ChatResult
from langchain_core.runnables import Runnable
from langchain_core.tools import BaseTool
from langchain_core.utils.function_calling import convert_to_openai_tool
from pydantic import BaseModel

from app_factory import models
from app_factory.cost import SCRIPTED_PREFIX
from app_factory.errors import ScriptError, ScriptExhaustedError
from app_factory.models import under_deadline
from app_factory.types import CallSink, ModelSlot

SCRIPTED_ID = "scripted"  # placeholder tool-call id in scripts; every reply gets a fresh one

Reply = AIMessage | Callable[[], AIMessage]
"""A scripted reply: a message, or a function called at each call that returns one."""


# Ported from Senate src/senate/graph/fake.py (_tool_call, say, call, calls).
def _tool_call(name: str, args: Mapping[str, Any] | None) -> ToolCall:
    return ToolCall(name=name, args=dict(args or {}), id=SCRIPTED_ID, type="tool_call")


def say(text: str) -> AIMessage:
    """A plain text reply with no tool calls."""
    return AIMessage(content=text)


def call(name: str, args: Mapping[str, Any] | None = None) -> AIMessage:
    """A reply that makes one tool call."""
    return AIMessage(content="", tool_calls=[_tool_call(name, args)])


def calls(*items: tuple[str, Mapping[str, Any]]) -> AIMessage:
    """A reply that makes several tool calls at once, in order."""
    return AIMessage(content="", tool_calls=[_tool_call(name, args) for name, args in items])


# Adapted from Senate src/senate/graph/fake.py (verdict, check: one call named after a schema).
def structured(schema: type[BaseModel] | str, args: Mapping[str, Any]) -> AIMessage:
    """A reply to `invoke_structured`: one tool call named after the schema's class (or the
    given name). `args` is plain data, so a test can script an invalid reply."""
    name = schema if isinstance(schema, str) else schema.__name__
    return call(name, args)


# Ported from Senate src/senate/graph/fake.py (with_usage).
def with_usage(
    reply: AIMessage,
    input_tokens: int,
    output_tokens: int,
    *,
    reasoning_tokens: int | None = None,
    reported_cost_usd: float | None = None,
) -> AIMessage:
    """A copy of `reply` carrying token usage, shaped as langchain-openai shapes a live
    reply: `usage_metadata`, and the raw `usage` under `response_metadata["token_usage"]`
    (`prompt_tokens`, `completion_tokens`, `total_tokens`, and `cost` when given, where
    OpenRouter puts its own cost)."""
    copy = reply.model_copy(deep=True)
    total = input_tokens + output_tokens
    usage = UsageMetadata(
        input_tokens=input_tokens, output_tokens=output_tokens, total_tokens=total
    )
    token_usage: dict[str, Any] = {
        "prompt_tokens": input_tokens,
        "completion_tokens": output_tokens,
        "total_tokens": total,
    }
    if reasoning_tokens is not None:
        usage["output_token_details"] = OutputTokenDetails(reasoning=reasoning_tokens)
        token_usage["completion_tokens_details"] = {"reasoning_tokens": reasoning_tokens}
    if reported_cost_usd is not None:
        token_usage["cost"] = reported_cost_usd
    copy.usage_metadata = usage
    copy.response_metadata = {**copy.response_metadata, "token_usage": token_usage}
    return copy


# Ported from Senate src/senate/graph/fake.py (RecordedCall).
@dataclass(frozen=True)
class RecordedCall:
    """One call to a scripted model, as the model saw it."""

    role: str
    slot: ModelSlot
    model_id: str
    messages: tuple[BaseMessage, ...]
    tools: tuple[str, ...]
    under_deadline: bool


# Adapted from Senate src/senate/graph/fake.py (ScriptedModels): role-keyed, not consumed.
class ScriptedModels:
    """A `ModelProvider` that answers each role with its one scripted reply, every time."""

    def __init__(
        self,
        replies: Mapping[str, Reply] | None = None,
        *,
        model_ids: Mapping[str, str] | None = None,
    ) -> None:
        """`model_ids` replaces the default `scripted-<slot>` id for the roles it names."""
        for role, model_id in (model_ids or {}).items():
            if not isinstance(model_id, str) or not model_id.strip():
                raise ValueError(f"the model id for role {role!r} must be a non-empty string")
        self._replies: dict[str, Reply] = dict(replies or {})
        self._model_ids: dict[str, str] = dict(model_ids or {})
        self._lock = threading.Lock()
        self._calls: list[RecordedCall] = []
        self._ids = itertools.count(1)

    def __call__(self, role: str, slot: ModelSlot) -> BaseChatModel:
        return ScriptedChatModel(
            owner=self, role=role, slot=slot, model_name=self.model_id(role, slot)
        )

    def model_id(self, role: str, slot: ModelSlot) -> str:
        """The model id a chat model for `role` and `slot` carries as `model_name`."""
        return self._model_ids.get(role, f"{SCRIPTED_PREFIX}{slot}")

    @property
    def calls(self) -> list[RecordedCall]:
        """Every call made, in order, including calls that raised a script error."""
        with self._lock:
            return list(self._calls)

    def calls_for(self, role: str) -> list[RecordedCall]:
        """The calls made by one role, in order."""
        return [c for c in self.calls if c.role == role]

    def _answer(self, record: RecordedCall) -> AIMessage:
        """Record the call and return a fresh copy of its role's reply. A callable reply is
        called outside the lock, so a blocking one does not block other roles."""
        with self._lock:
            self._calls.append(record)
            reply = self._replies.get(record.role)
        if reply is None:
            raise ScriptExhaustedError(f"no scripted reply for role {record.role}")
        scripted = reply() if callable(reply) else reply
        with self._lock:
            fresh_ids = [f"call_{next(self._ids)}" for _ in scripted.tool_calls]
        return _fresh_copy(scripted, fresh_ids)


# Ported from Senate src/senate/graph/fake.py (_fresh_copy).
def _fresh_copy(scripted: AIMessage, ids: Sequence[str]) -> AIMessage:
    """A deep copy of `scripted` with no message id and the given tool-call ids."""
    copy = scripted.model_copy(deep=True)
    copy.id = None
    copy.tool_calls = [
        ToolCall(name=tc["name"], args=tc["args"], id=new_id, type="tool_call")
        for tc, new_id in zip(copy.tool_calls, ids, strict=True)
    ]
    return copy


# Ported from Senate src/senate/graph/fake.py (ScriptedChatModel).
class ScriptedChatModel(BaseChatModel):
    """The chat model `ScriptedModels` hands out: one role, one slot, one shared script."""

    owner: ScriptedModels
    role: str
    slot: ModelSlot
    model_name: str
    """As on ChatOpenAI: the id the meter books and prices."""

    @property
    def _llm_type(self) -> str:
        return "app-factory-scripted"

    def bind_tools(
        self,
        tools: Sequence[dict[str, Any] | type | Callable[..., Any] | BaseTool],
        *,
        tool_choice: str | None = None,
        **kwargs: Any,
    ) -> Runnable[LanguageModelInput, AIMessage]:
        """Bind tools as a live OpenAI-style client does: as `convert_to_openai_tool` schemas."""
        formatted = [convert_to_openai_tool(t) for t in tools]
        if tool_choice is not None:
            kwargs["tool_choice"] = tool_choice
        return super().bind(tools=formatted, **kwargs)

    def _generate(
        self,
        messages: list[BaseMessage],
        stop: list[str] | None = None,
        run_manager: CallbackManagerForLLMRun | None = None,
        **kwargs: Any,
    ) -> ChatResult:
        bound = tuple(t["function"]["name"] for t in kwargs.get("tools") or [])
        record = RecordedCall(
            role=self.role,
            slot=self.slot,
            model_id=self.model_name,
            messages=tuple(messages),
            tools=bound,
            under_deadline=under_deadline(),
        )
        reply = self.owner._answer(record)
        unbound = [tc["name"] for tc in reply.tool_calls if tc["name"] not in bound]
        if unbound:
            raise ScriptError(
                f"{self.role} scripted a call to {', '.join(unbound)}, "
                f"but the bound tools are: {', '.join(bound) or '(none)'}"
            )
        return ChatResult(generations=[ChatGeneration(message=reply)])


# --- the scripted embedder (ADR-015 section 6) ---

EMBED_DIMS = 64
SCRIPTED_EMBEDDING_MODEL = f"{SCRIPTED_PREFIX}blake2b-{EMBED_DIMS}"
"""The model id of the scripted embedder's vectors and calls: scripted, so it costs 0."""
_WORD = re.compile(r"\w+")


def scripted_vector(text: str, dims: int = EMBED_DIMS) -> list[float]:
    """A bag-of-words vector: each lower-cased word (`\\w+`) hashed with `hashlib.blake2b`
    (never Python's salted `hash()`) into one of `dims` dimensions, summed, L2-normalised.
    A text with no word gives the zero vector."""
    vector = [0.0] * dims
    for word in _WORD.findall(text.lower()):
        digest = hashlib.blake2b(word.encode("utf-8"), digest_size=8).digest()
        vector[int.from_bytes(digest, "little") % dims] += 1.0
    norm = math.sqrt(sum(x * x for x in vector))
    return [x / norm for x in vector] if norm else vector


@dataclass
class ScriptedEmbeddingClient:
    """Stands in for `openai.OpenAI` in `models.embed`: `client.embeddings.create(model=...,
    input=[...])` answers with `scripted_vector`s and no usage. `fail`, when set, is called
    first (a test makes it raise or block). Every call is recorded: the texts and whether it
    ran under the deadline."""

    fail: Callable[[], None] | None = None
    calls: list[tuple[tuple[str, ...], bool]] = field(default_factory=list)

    @property
    def embeddings(self) -> "ScriptedEmbeddingClient":
        return self

    def create(self, *, model: str, input: Sequence[str], **kwargs: Any) -> Any:
        del model, kwargs
        self.calls.append((tuple(input), under_deadline()))
        if self.fail is not None:
            self.fail()
        data = [SimpleNamespace(index=i, embedding=scripted_vector(t)) for i, t in enumerate(input)]
        return SimpleNamespace(data=data, usage=None)


@dataclass
class ScriptedEmbedder:
    """The engine's embedder offline (`models.Embedder`): every call goes through
    `models.embed` with a `ScriptedEmbeddingClient`, so it is budget-checked, under the
    deadline and booked like a live call (cost 0, `scripted`)."""

    client: ScriptedEmbeddingClient = field(default_factory=ScriptedEmbeddingClient)
    model: str = SCRIPTED_EMBEDDING_MODEL

    def __call__(
        self,
        texts: Sequence[str],
        *,
        server: Mapping[str, Any] | None,
        role: str,
        sink: CallSink,
    ) -> list[list[float]]:
        del server  # offline: no server
        return models.embed(
            texts, client=self.client, model=self.model, base_url=None, role=role, sink=sink
        )
