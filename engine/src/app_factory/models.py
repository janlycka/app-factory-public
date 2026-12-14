"""The one model entry point: the provider protocol, the wall-clock deadline, the budget check
and the meter (ADR-002 section 7, hard rules 4 and 7).

Ported from Senate `src/senate/graph/models.py`, with its in-memory `Recorder` replaced by a
`CallSink` (`types.py`). The live provider (`live_provider`, `LiveModels`; ADR-004) talks to
OpenRouter, a custom OpenAI-compatible server, OpenAI, or Anthropic through `ChatAnthropic`
(ADR-008); the key is picked by `config.key_for`, called through the module.

Every model call goes through `invoke_model` or `invoke_structured`, and every embedding
call through `embed` (ADR-015 section 3). Each asks
`sink.budget()` first and raises `CapReachedError` without calling the model (and without
booking anything: no call was made) when it gives a reason. The call then runs in a daemon
thread, and control comes back when the deadline passes, whether or not the call returned. A
client read timeout alone does not bound a call (carried-over lesson).

Each call is booked exactly once with `sink.book`, also when it fails or runs out of time.
The meter is our own code after the call, not a callback, so an error in it raises
`MeterError` instead of booking $0 (carried-over lesson).
"""

import base64
import binascii
import contextvars
import json
import re
import threading
import time
from collections.abc import Callable, Mapping, Sequence
from concurrent.futures import Future
from contextlib import nullcontext
from datetime import UTC, datetime
from pathlib import Path
from typing import Any, Protocol
from urllib.parse import urlsplit

import anthropic
import httpx
import httpx2
import openai
from langchain_anthropic import ChatAnthropic
from langchain_core.exceptions import ModelRefusalError
from langchain_core.language_models import BaseChatModel
from langchain_core.messages import AIMessage, BaseMessage
from langchain_core.runnables import Runnable, RunnableBinding
from langchain_openai import ChatOpenAI
from pydantic import BaseModel

from app_factory import config
from app_factory.config import ModelServer
from app_factory.cost import call_cost_at, usage_of
from app_factory.errors import (
    CapReachedError,
    EngineError,
    HostNotAllowedError,
    MeterError,
    ModelDeadlineError,
    ModelRefusedError,
    ModelTransientError,
    SettingsError,
    StructuredOutputError,
)
from app_factory.record import RecordSink
from app_factory.types import CallOutcome, CallSink, ModelCallRecord, ModelSlot, ServerKind

_under_deadline: contextvars.ContextVar[bool] = contextvars.ContextVar(
    "app_factory_under_deadline", default=False
)
_request_seconds: contextvars.ContextVar[float | None] = contextvars.ContextVar(
    "app_factory_request_seconds", default=None
)
"""The HTTP timeout of the call running in this context: its deadline plus
`REQUEST_MARGIN_SECONDS`, set by `_run_metered`, applied by the pinned clients' hook."""


# Ported from Senate src/senate/graph/models.py (ModelProvider).
class ModelProvider(Protocol):
    """Gives the chat model for a role and slot.

    `role` names the stage and round (`shape`, `builder:r0`, `reviewer:r1`, `learner`); a
    live provider ignores it, the scripted one answers by it.
    """

    def __call__(self, role: str, slot: ModelSlot) -> BaseChatModel: ...


def _flagged[T](fn: Callable[[], T]) -> T:
    _under_deadline.set(True)
    return fn()


# Ported from Senate src/senate/graph/models.py (call_with_deadline).
def call_with_deadline[T](fn: Callable[[], T], *, seconds: float, what: str) -> T:
    """`fn()` run in a new daemon thread; `ModelDeadlineError` if it has no answer in time.

    The thread runs in a copy of the caller's context (so LangGraph's run config and
    callbacks follow it) with the `under_deadline()` flag set. An abandoned thread keeps
    running until the client's own timeout ends it; being a daemon, it never blocks exit.
    An exception raised by `fn`, including its own `TimeoutError`, propagates unchanged.
    """
    context = contextvars.copy_context()
    future: Future[T] = Future()

    def run() -> None:
        if not future.set_running_or_notify_cancel():
            return
        try:
            result = context.run(_flagged, fn)
        except BaseException as exc:
            future.set_exception(exc)
        else:
            future.set_result(result)

    threading.Thread(target=run, name=f"deadline: {what}", daemon=True).start()
    try:
        return future.result(timeout=seconds)
    except TimeoutError:
        if future.done():  # fn finished, maybe with its own TimeoutError: report that
            return future.result()
        raise ModelDeadlineError(f"{what} gave no answer within {seconds:g} s") from None


# Ported from Senate src/senate/graph/models.py (under_deadline).
def under_deadline() -> bool:
    """True only inside `call_with_deadline`; the scripted model records it to prove every
    call is wrapped."""
    return _under_deadline.get()


# Ported from Senate src/senate/graph/models.py (model_id_of).
def model_id_of(model: Runnable[Any, Any]) -> str:
    """The model id a chat model was built with: `RunnableBinding`s unwrapped, then its
    `model_name` (or `model`, as `ChatAnthropic` names it) when that is a non-empty string,
    else ""."""
    inner: Any = model
    while isinstance(inner, RunnableBinding):
        inner = inner.bound
    for attr in ("model_name", "model"):
        name = getattr(inner, attr, None)
        if isinstance(name, str) and name:
            return name
    return ""


def base_url_of(model: Runnable[Any, Any]) -> str | None:
    """The base URL a live chat model sends to (`RunnableBinding`s unwrapped, as
    `model_id_of`), or None for a model with none (the scripted one)."""
    inner: Any = model
    while isinstance(inner, RunnableBinding):
        inner = inner.bound
    for attr in ("openai_api_base", "anthropic_api_url"):
        url = getattr(inner, attr, None)
        if isinstance(url, str) and url:
            return url
    return None


LOCAL_MARK = "factory_marked_local"
"""The chat model's `metadata` key that carries `FACTORY_MODEL_LOCAL=1` (M24 C1) from the
provider to the meter: a model of a `custom` server marked local holds it as True."""


def local_of(model: Runnable[Any, Any]) -> bool:
    """Whether `model` (`RunnableBinding`s unwrapped) belongs to a `custom` server marked
    local by `FACTORY_MODEL_LOCAL=1` (`LOCAL_MARK` in its metadata)."""
    inner: Any = model
    while isinstance(inner, RunnableBinding):
        inner = inner.bound
    metadata = getattr(inner, "metadata", None)
    return isinstance(metadata, Mapping) and metadata.get(LOCAL_MARK) is True


def server_of(model: Runnable[Any, Any]) -> ServerKind:
    """`scripted` (no base URL), `openrouter`, `anthropic`, `openai` or `custom`, from the
    URL the model uses."""
    return _server_kind(base_url_of(model))


# --- the live provider (ADR-004 section 3; 10.2, 10.7) ---

ANTHROPIC_MAX_TOKENS = 16_000
"""`max_tokens` of every Anthropic request (ADR-008 section 3); the API requires one."""
MODEL_TIMEOUT_SECONDS = 120.0
"""The HTTP client's timeout outside a metered call. Inside one, each request's timeout is
the call's deadline plus `REQUEST_MARGIN_SECONDS`, so the client never gives up before the
deadline does (a builder call has 180 s); the deadline is the bound a caller waits for."""
REQUEST_MARGIN_SECONDS = 30.0
_DROPPED_HEADERS = ("openai-organization", "openai-project")


# Ported from Senate src/senate/graph/models.py (usage_accounting).
def usage_accounting(base_url: str) -> dict[str, Any]:
    """The request body field that asks OpenRouter for usage accounting, so its own cost
    comes back in the reply's `usage.cost`. OpenRouter's own field: sent to OpenRouter only;
    another server gets none."""
    return {"usage": {"include": True}} if config.is_openrouter(base_url) else {}


def _origin(url: str) -> tuple[str, str, int]:
    parts = urlsplit(url)
    scheme = parts.scheme.lower()
    return scheme, (parts.hostname or "").lower(), parts.port or (443 if scheme == "https" else 80)


def _http_clients(
    base_url: str, transport: Any, timeout: float, lib: Any = httpx
) -> tuple[Any, Any]:
    """HTTP clients pinned to `base_url`'s origin: no redirects, no proxy or settings from
    the environment (so the key cannot travel through `HTTPS_PROXY`), the OpenAI
    organization and project headers dropped, and a request to any other origin refused
    before it is sent (hard rule 9). `lib` is `httpx` (the openai SDK) or `httpx2` (the
    anthropic SDK, ADR-008), which has the same API; `transport` must be of the same."""
    origin = _origin(base_url)

    def check(request: Any) -> None:
        url = request.url
        port = url.port or (443 if url.scheme == "https" else 80)
        if (url.scheme, url.host.lower(), port) != origin:
            raise HostNotAllowedError("a model request to another host was refused")
        for name in _DROPPED_HEADERS:
            if name in request.headers:
                del request.headers[name]
        seconds = _request_seconds.get()
        if seconds is not None:  # inside a metered call: outlast its deadline
            request.extensions["timeout"] = lib.Timeout(seconds).as_dict()

    async def check_async(request: Any) -> None:
        check(request)

    sync = lib.Client(
        transport=transport,
        follow_redirects=False,
        trust_env=False,
        timeout=timeout,
        event_hooks={"request": [check]},
    )
    async_transport = transport if isinstance(transport, lib.AsyncBaseTransport) else None
    asynchronous = lib.AsyncClient(
        transport=async_transport,
        follow_redirects=False,
        trust_env=False,
        timeout=timeout,
        event_hooks={"request": [check_async]},
    )
    return sync, asynchronous


# Adapted from Senate src/senate/graph/models.py (live_models).
def live_provider(
    server: ModelServer,
    *,
    env_file: Path,
    transport: Any = None,
    timeout: float = MODEL_TIMEOUT_SECONDS,
) -> "ModelProvider":
    """A provider of chat models for `server`: `ChatAnthropic` for `anthropic` (ADR-008
    section 3), else `ChatOpenAI`. The `light` slot uses the light model, `builder` and
    `heavy` the builder model. The key is read (env file, then the process environment)
    and picked by `config.key_for` each time a model is handed out, so a missing key fails
    at the first call, not at start. `transport` is for tests: an `httpx.MockTransport`,
    or an `httpx2.MockTransport` for `anthropic`."""
    anthropic_server = server.server == "anthropic"
    lib = httpx2 if anthropic_server else httpx
    sync_client, async_client = _http_clients(server.base_url, transport, timeout, lib)

    def provider(role: str, slot: ModelSlot) -> BaseChatModel:
        del role  # a live model does not depend on who calls it
        key = config.key_for(server.base_url, config.env_values(env_file))
        model = server.light_model if slot == "light" else server.builder_model
        if anthropic_server:
            # No temperature/top_p/top_k, no `thinking` (ADR-008 section 3). The proxy is
            # set to None so `ANTHROPIC_PROXY` is never read; the pinned clients ignore
            # the environment's proxies.
            return ChatAnthropic(  # pyright reads the fields' aliases
                model_name=model,
                api_key=key,
                base_url=server.base_url,
                max_retries=0,
                timeout=timeout,
                max_tokens_to_sample=ANTHROPIC_MAX_TOKENS,
                stop=None,
                anthropic_proxy=None,
                http_client=sync_client,
                http_async_client=async_client,
            )
        return ChatOpenAI(
            model=model,
            base_url=server.base_url,
            api_key=key,
            organization=None,
            timeout=timeout,
            max_retries=0,
            use_responses_api=False,
            http_client=sync_client,
            http_async_client=async_client,
            extra_body=usage_accounting(server.base_url) or None,
            metadata={LOCAL_MARK: True} if server.local_by_flag else None,
        )

    return provider


class LiveModels:
    """The engine's live provider: `for_run(stored)` gives the provider for the server a
    run stored when it started (ADR-004 10.4). Called without a run, it refuses."""

    def __init__(self, env_file: Path, *, transport: Any = None, model_local: bool = False) -> None:
        self.env_file = env_file
        self.transport = transport
        self.model_local = model_local
        """`FACTORY_MODEL_LOCAL=1` (M24 C1): every custom server it hands out is local."""
        self._lock = threading.Lock()
        self._providers: dict[ModelServer, ModelProvider] = {}

    def for_run(self, stored: Mapping[str, Any] | None) -> "ModelProvider":
        if stored is None:
            raise SettingsError(["model_server"])
        server = config.validate_model_server(*(stored.get(f) for f in config.FIELDS))
        return self.for_server(server)

    def for_server(self, server: ModelServer) -> "ModelProvider":
        server = config.mark_local(server, self.model_local)
        with self._lock:
            provider = self._providers.get(server)
            if provider is None:
                provider = live_provider(server, env_file=self.env_file, transport=self.transport)
                self._providers[server] = provider
            return provider

    def __call__(self, role: str, slot: ModelSlot) -> BaseChatModel:
        raise SettingsError(["model_server"])


def _now() -> datetime:
    return datetime.now(UTC)


# Adapted from Senate src/senate/graph/models.py (Recorder.book_call).
def _book(
    sink: CallSink,
    *,
    role: str,
    model_id: str,
    base_url: str | None,
    at: datetime,
    started: float,
    outcome: CallOutcome,
    reply: AIMessage | None,
    error: str | None,
    local: bool = False,
) -> None:
    """Book one `ModelCallRecord` on `sink`. A failure here, in building the record or in
    `sink.book`, raises `MeterError` (its cause chained), never swallowed; an
    `AssertionError` (a test's or the scripted model's) passes through as is."""
    try:
        duration_ms = max(0, round((time.monotonic() - started) * 1000))
        usage = None if reply is None else usage_of(reply)
        cost_usd, cost_status = call_cost_at(base_url, model_id, reply, local=local)
        record = ModelCallRecord(
            role=role,
            model_id=model_id,
            at=at,
            duration_ms=duration_ms,
            outcome=outcome,
            input_tokens=None if usage is None else usage["input_tokens"],
            output_tokens=None if usage is None else usage["output_tokens"],
            cost_usd=cost_usd,
            cost_status=cost_status,
            error=error,
            server=_server_kind(base_url),
        )
        sink.book(record)
    except AssertionError:
        raise
    except Exception as exc:
        raise MeterError(f"the meter failed: {type(exc).__name__}") from exc


def _server_kind(base_url: str | None) -> ServerKind:
    if base_url is None:
        return "scripted"
    if config.is_anthropic(base_url):
        return "anthropic"
    if config.is_openai(base_url):
        return "openai"
    return "openrouter" if config.is_openrouter(base_url) else "custom"


def check_budget(sink: CallSink) -> None:
    """`CapReachedError` when `sink.budget()` gives a reason (hard rule 4): before every
    model call, and before each builder check."""
    reason = sink.budget()
    if reason is not None:
        raise CapReachedError(reason)


_TRANSIENT_STATUS = frozenset({408, 429})
_TIMEOUT_STATUS = frozenset({408, 504})
_TIMEOUT_WORDS = re.compile(r"\b(?:timed|time)[\s-]?out\b", re.IGNORECASE)
"""A timeout named in whole words ("timed out", "timeout", "time-out"); not `timeout_ms`."""
RETRY_AFTER_MAX = 60.0
"""The longest `Retry-After` honoured, in seconds (M24 B1)."""


_SDK_MODULES = frozenset({"openai", "anthropic"})


def provider_error_name(exc: BaseException) -> str:
    """The SDK's class name under the LangChain subclass (`AuthenticationError`, not
    `OpenAIAuthenticationError` or `AnthropicAuthenticationError`); the cause's for a
    `ModelTransientError`; else the class's own name."""
    if isinstance(exc, ModelTransientError):
        return exc.cause
    for cls in type(exc).__mro__:
        if cls.__module__.split(".")[0] in _SDK_MODULES:
            return cls.__name__
    return type(exc).__name__


def retry_after(exc: openai.APIStatusError | anthropic.APIStatusError) -> float | None:
    """The server's `Retry-After` in seconds (at most `RETRY_AFTER_MAX`), or None when it
    sent none or not a number of seconds (an HTTP date is not read)."""
    try:
        value = exc.response.headers.get("retry-after")
    except Exception:  # a response without headers (a test double)
        return None
    if value is None:
        return None
    try:
        seconds = float(str(value).strip())
    except ValueError:
        return None
    if seconds != seconds or seconds < 0:  # NaN or negative
        return None
    return min(seconds, RETRY_AFTER_MAX)


def _names_a_timeout(exc: openai.APIStatusError | anthropic.APIStatusError) -> bool:
    """True when the error's message or body names a timeout. Only the verdict is kept,
    never the text (hard rule 6)."""
    try:
        body = json.dumps(exc.body, default=str)
    except (TypeError, ValueError):
        body = ""
    return bool(_TIMEOUT_WORDS.search(f"{exc.message} {body}"))


def is_provider_error(exc: BaseException) -> bool:
    """True for an error raised by a provider SDK (openai, anthropic), whose message may
    carry the server's text."""
    return any(cls.__module__.split(".")[0] in _SDK_MODULES for cls in type(exc).__mro__)


def transient(exc: Exception, what: str) -> ModelTransientError | None:
    """`ModelTransientError` for a provider error a retry may cure: no connection or the
    client's timeout (`APIConnectionError`, `APITimeoutError` included, of either SDK), a
    408, a 429 or a 5xx (Anthropic's 529 too), or any status whose message or body names a
    timeout (a proxy's 400 "upstream request timed out"); else None (a 400, 401, 403 or
    404 is not retried and keeps its class). M24: it carries the server's `Retry-After`
    and whether a timeout cut the request (the client's, a 504 or 408, or a body naming
    one)."""
    if isinstance(exc, openai.APIConnectionError | anthropic.APIConnectionError):
        timed_out = isinstance(exc, openai.APITimeoutError | anthropic.APITimeoutError)
        return ModelTransientError(what, provider_error_name(exc), timed_out=timed_out)
    if isinstance(exc, openai.APIStatusError | anthropic.APIStatusError):
        status = exc.status_code
        timed_out = status in _TIMEOUT_STATUS or _names_a_timeout(exc)
        if status in _TRANSIENT_STATUS or status >= 500 or timed_out:
            return ModelTransientError(
                what,
                provider_error_name(exc),
                status,
                retry_after=retry_after(exc),
                timed_out=timed_out,
            )
    return None


def timed_out(exc: BaseException) -> bool:
    """True when a timeout cut the call (M24 B2): the engine's deadline, or a transient
    error that names one."""
    if isinstance(exc, ModelDeadlineError):
        return True
    return isinstance(exc, ModelTransientError) and exc.timed_out


REFUSED = "refused"
"""The error booked for a refused call (ADR-008 section 3)."""


def refused(reply: AIMessage) -> bool:
    """True when the reply is a refusal: Anthropic's `stop_reason` `refusal`."""
    return reply.response_metadata.get("stop_reason") == "refusal"


# Adapted from Senate src/senate/graph/models.py (run_metered).
def _run_metered[T](
    fn: Callable[[], T],
    *,
    model_id: str,
    base_url: str | None,
    seconds: float,
    what: str,
    role: str,
    sink: CallSink,
    reply_of: Callable[[T], AIMessage | None],
    translate: Callable[[Exception], Exception | None] = lambda _: None,
    local: bool = False,
) -> T:
    """`fn()` under the deadline, booked once on `sink` whatever happens.

    A failed call is booked under the provider's own class name, then re-raised (or, when
    `translate` gives one, its replacement is raised instead, from None; else a transient
    provider error becomes `ModelTransientError`). A reply is booked before it is returned.
    A refused reply (`stop_reason` `refusal`, ADR-008 section 3) is booked as failed with
    error `refused` and its usage, then `ModelRefusedError` is raised.
    The HTTP requests of the call get a timeout beyond `seconds`.
    """
    call = (
        sink.model_call(
            role=role,
            model_id=model_id,
            server=_server_kind(base_url),
            initial_cost=call_cost_at(base_url, model_id, None, local=local),
        )
        if isinstance(sink, RecordSink)
        else nullcontext((_now(), sink))
    )
    with call as (at, sink):
        started = time.monotonic()
        token = _request_seconds.set(seconds + REQUEST_MARGIN_SECONDS)
        try:
            result = call_with_deadline(fn, seconds=seconds, what=what)
        except ModelDeadlineError:
            _book(
                sink,
                role=role,
                model_id=model_id,
                base_url=base_url,
                local=local,
                at=at,
                started=started,
                outcome="deadline",
                reply=None,
                error=ModelDeadlineError.__name__,
            )
            raise
        except Exception as exc:  # the scripted model's AssertionErrors too: booked, re-raised
            _book(
                sink,
                role=role,
                model_id=model_id,
                base_url=base_url,
                local=local,
                at=at,
                started=started,
                outcome="error",
                reply=None,
                error=type(exc).__name__,
            )
            replacement = translate(exc) or transient(exc, what)
            if replacement is not None:
                raise replacement from None
            raise
        finally:
            _request_seconds.reset(token)
        reply = reply_of(result)
        if reply is not None and refused(reply):
            _book(
                sink,
                role=role,
                model_id=model_id,
                base_url=base_url,
                local=local,
                at=at,
                started=started,
                outcome="error",
                reply=reply,
                error=REFUSED,
            )
            raise ModelRefusedError(f"{what} refused to answer")
        try:
            _book(
                sink,
                role=role,
                model_id=model_id,
                base_url=base_url,
                local=local,
                at=at,
                started=started,
                outcome="ok",
                reply=reply,
                error=None,
            )
        except MeterError as exc:
            exc.received = result  # the call succeeded: its result is kept on the error
            raise
        return result


# Adapted from Senate src/senate/graph/models.py (invoke_model).
def invoke_model(
    model: Runnable[Any, AIMessage],
    messages: Sequence[BaseMessage],
    *,
    seconds: float,
    what: str,
    role: str,
    sink: CallSink,
) -> AIMessage:
    """`model.invoke(messages)` after the budget check, under the wall-clock deadline,
    booked once on `sink`."""
    check_budget(sink)
    return _run_metered(
        lambda: model.invoke(list(messages)),
        model_id=model_id_of(model),
        base_url=base_url_of(model),
        local=local_of(model),
        seconds=seconds,
        what=what,
        role=role,
        sink=sink,
        reply_of=lambda reply: reply if isinstance(reply, AIMessage) else None,
    )


def _raw_reply(result: Any) -> AIMessage | None:
    raw = result.get("raw") if isinstance(result, Mapping) else None
    return raw if isinstance(raw, AIMessage) else None


# Adapted from Senate src/senate/graph/models.py (invoke_structured).
def invoke_structured[S: BaseModel](
    model: BaseChatModel,
    schema: type[S],
    messages: Sequence[BaseMessage],
    *,
    seconds: float,
    what: str,
    role: str,
    sink: CallSink,
    json_schema: bool = False,
) -> S:
    """One structured reply of type `schema`, after the budget check, under the wall-clock
    deadline, booked once on `sink`.

    `method="function_calling"` (one tool named after the schema, parsed by
    `PydanticToolsParser`), so a live model and the scripted one take the same path; on
    Anthropic `method="json_schema"` (structured outputs; current models refuse a forced
    tool choice, ADR-008 section 3). Always `include_raw=True`, so the raw reply's usage is
    booked; a parse failure then comes back in `parsing_error` instead of being raised.
    A refusal raises `ModelRefusedError` (booked as failed, its cost from the usage).

    The call is booked first. A reply with no tool call, an invalid one or a refusal then
    raises `StructuredOutputError` naming `what` and the schema only, never the reply.
    `ModelDeadlineError` and the scripted model's `AssertionError`s pass through unchanged.
    A meter failure raises `MeterError`; after a reply, its `received` is the parsed reply
    (or None).

    `json_schema`: on a live `ChatOpenAI`, ask with `method="json_schema"` (a server whose
    model answers a schema but not a forced tool call; ADR-012 section 4). Any other model,
    the scripted one included, keeps its path.
    """
    check_budget(sink)
    base_url = base_url_of(model)
    method = "json_schema" if base_url is not None and config.is_anthropic(base_url) else None
    if json_schema and isinstance(model, ChatOpenAI):
        method = "json_schema"
    structured = model.with_structured_output(
        schema, method=method or "function_calling", include_raw=True
    )

    def failed() -> StructuredOutputError:
        return StructuredOutputError(f"{what} gave no valid {schema.__name__}")

    def translate(exc: Exception) -> Exception | None:
        # ValueError covers pydantic's ValidationError and OutputParserException; their text
        # holds the model's reply, so it is dropped.
        return failed() if isinstance(exc, ValueError | ModelRefusalError) else None

    def parse(result: Any) -> S | None:
        parsed = result.get("parsed") if isinstance(result, Mapping) else None
        if not isinstance(result, Mapping) or result.get("parsing_error") is not None:
            return None
        return parsed if isinstance(parsed, schema) else None

    try:
        result = _run_metered(
            lambda: structured.invoke(list(messages)),
            model_id=model_id_of(model),
            base_url=base_url_of(model),
            local=local_of(model),
            seconds=seconds,
            what=what,
            role=role,
            sink=sink,
            reply_of=_raw_reply,
            translate=translate,
        )
    except MeterError as exc:
        # The meter failed after a reply: the error carries the parsed reply, or None.
        if exc.received is not None:
            exc.received = parse(exc.received)
        raise
    parsed = parse(result)
    if parsed is None:
        raise failed()
    return parsed


# --- embeddings (ADR-015 section 3; hard rules 4, 7, 9) ---

EMBED_SECONDS = 20.0
"""The wall-clock deadline of one embedding call."""
NO_EMBEDDINGS = "no-embeddings"


class NoEmbeddingsError(EngineError):
    """The run's server has no embeddings route (`anthropic`): no call is made."""


class EmbeddingReplyError(EngineError):
    """An embedding reply did not hold one vector of numbers per text."""


def embedding_model_id(server: ServerKind | str, model: str, *, model_set: bool = True) -> str:
    """The model id an embedding call sends: on `openai` the `openai/` prefix is dropped;
    on `anthropic` there is no embeddings route (`NoEmbeddingsError`); on `custom` without
    `FACTORY_EMBEDDING_MODEL` (`model_set` false, M24 C2) none is asked for either, since
    the default names an OpenAI model a plain server rarely has; else as set."""
    if server == "anthropic" or (server == "custom" and not model_set):
        raise NoEmbeddingsError(NO_EMBEDDINGS)
    if server == "openai":
        return model.removeprefix("openai/")
    return model


def _embed_reply(result: Any) -> AIMessage | None:
    """The embedding reply as the meter reads a chat reply: the input tokens as usage (0
    output tokens) and OpenRouter's own `usage.cost` where `call_cost_at` looks for it. No
    usage: None, so the cost is decided by the URL rules alone (unknown unless local or
    scripted)."""
    usage = getattr(result, "usage", None)
    tokens = getattr(usage, "prompt_tokens", None)
    if isinstance(tokens, bool) or not isinstance(tokens, int):
        return None
    token_usage: dict[str, Any] = {"prompt_tokens": tokens, "total_tokens": tokens}
    cost = getattr(usage, "cost", None)
    if cost is None:
        cost = (getattr(usage, "model_extra", None) or {}).get("cost")
    if cost is not None:
        token_usage["cost"] = cost
    return AIMessage(
        content="",
        usage_metadata={"input_tokens": tokens, "output_tokens": 0, "total_tokens": tokens},
        response_metadata={"token_usage": token_usage},
    )


def _vectors(result: Any, count: int) -> list[list[float]]:
    data = getattr(result, "data", None)
    if not isinstance(data, list) or len(data) != count:
        raise EmbeddingReplyError("embed gave no vector per text")
    items = sorted(data, key=lambda d: int(getattr(d, "index", 0)))
    out: list[list[float]] = []
    for item in items:
        values = getattr(item, "embedding", None)
        if not isinstance(values, list) or not values:
            raise EmbeddingReplyError("embed gave no vector per text")
        if not all(isinstance(x, int | float) and not isinstance(x, bool) for x in values):
            raise EmbeddingReplyError("embed gave no vector per text")
        out.append([float(x) for x in values])
    return out


def _host_refused(exc: BaseException) -> bool:
    seen: BaseException | None = exc
    for _ in range(8):
        if seen is None:
            return False
        if isinstance(seen, HostNotAllowedError):
            return True
        seen = seen.__cause__ or seen.__context__
    return False


def embed(
    texts: Sequence[str],
    *,
    client: Any,
    model: str,
    base_url: str | None,
    role: str,
    sink: CallSink,
    seconds: float = EMBED_SECONDS,
    local: bool = False,
) -> list[list[float]]:
    """The one entry point for embeddings (ADR-015 section 3): one vector per text.

    `client` is an `openai.OpenAI` built by `embedding_client` (pinned to the server's
    origin, `max_retries=0`), or the scripted stand-in (`base_url` None). As every model
    call: the budget check first (`CapReachedError`, nothing booked), then the call under
    the wall-clock deadline, booked once whatever happens, by `call_cost_at`'s URL rules
    (a local custom server $0, OpenRouter its reported cost, a remote custom server
    unknown); a failed meter raises `MeterError`. A request to another host is refused
    before it is sent and raised as `HostNotAllowedError`."""
    check_budget(sink)
    extra = usage_accounting(base_url) if base_url is not None else {}
    batch = list(texts)

    def call() -> Any:
        kwargs: dict[str, Any] = {"model": model, "input": batch, "encoding_format": "float"}
        if extra:
            kwargs["extra_body"] = extra
        return client.embeddings.create(**kwargs)

    def translate(exc: Exception) -> Exception | None:
        if _host_refused(exc):
            return HostNotAllowedError("an embedding request to another host was refused")
        return None

    result = _run_metered(
        call,
        model_id=model,
        base_url=base_url,
        seconds=seconds,
        what="embed",
        role=role,
        sink=sink,
        reply_of=_embed_reply,
        translate=translate,
        local=local,
    )
    return _vectors(result, len(batch))


def keyword_only_reason(exc: BaseException) -> str | None:
    """Why a search falls back to keywords only, for an embedding failure that allows it
    (ADR-015 section 3): `no-embeddings`, `deadline`, `host` (pinning), `transport` (no
    connection, the client's timeout), `http` (an HTTP status), `reply` (no vector per
    text). None for every other error, `CapReachedError` and `MeterError` included: those
    propagate and stop the run (hard rule 4)."""
    if isinstance(exc, NoEmbeddingsError):
        return NO_EMBEDDINGS
    if isinstance(exc, ModelDeadlineError):
        return "deadline"
    if isinstance(exc, HostNotAllowedError):
        return "host"
    if isinstance(exc, EmbeddingReplyError):
        return "reply"
    if isinstance(exc, ModelTransientError):
        return "transport" if exc.status is None else "http"
    if isinstance(exc, openai.APIStatusError):
        return "http"
    if isinstance(exc, openai.APIConnectionError):
        return "transport"
    return None


class Embedder(Protocol):
    """What the engine embeds with (`Ctx.embedder`): `model` names the stored vectors;
    a call embeds `texts` for a run on the server it stored (`server`, None offline), booked
    on `sink`."""

    @property
    def model(self) -> str: ...

    def __call__(
        self,
        texts: Sequence[str],
        *,
        server: Mapping[str, Any] | None,
        role: str,
        sink: CallSink,
    ) -> list[list[float]]: ...


def embedding_client(
    server: ModelServer,
    *,
    env_file: Path,
    transport: Any = None,
    timeout: float = MODEL_TIMEOUT_SECONDS,
) -> openai.OpenAI:
    """An `openai.OpenAI` client for `server`'s embeddings: the pinned HTTP client (hard
    rule 9), the key picked by `config.key_for`, no retries. Not `OpenAIEmbeddings` (it
    reports no cost and its tokenizer fetches from another host)."""
    sync_client, _ = _http_clients(server.base_url, transport, timeout)
    key = config.key_for(server.base_url, config.env_values(env_file))
    return openai.OpenAI(
        base_url=server.base_url,
        api_key=key.get_secret_value(),
        organization=None,
        project=None,
        http_client=sync_client,
        max_retries=0,
        timeout=timeout,
    )


class LiveEmbedder:
    """The engine's live embedder: each call goes to the server the run stored when it
    started (or, for the library's own entries, the current one), with the model
    `FACTORY_EMBEDDING_MODEL`. `model_set` says whether that variable was set (M24 C2: a
    custom server gets no call without it); `model_local` is `FACTORY_MODEL_LOCAL` (C1)."""

    def __init__(
        self,
        env_file: Path,
        model: str,
        *,
        transport: Any = None,
        model_set: bool = True,
        model_local: bool = False,
    ) -> None:
        self.env_file = env_file
        self.model = model
        self.transport = transport
        self.model_set = model_set
        self.model_local = model_local

    def __call__(
        self,
        texts: Sequence[str],
        *,
        server: Mapping[str, Any] | None,
        role: str,
        sink: CallSink,
    ) -> list[list[float]]:
        if server is None:
            raise SettingsError(["model_server"])
        valid = config.validate_model_server(*(server.get(f) for f in config.FIELDS))
        valid = config.mark_local(valid, self.model_local)
        model_id = embedding_model_id(valid.server, self.model, model_set=self.model_set)
        client = embedding_client(valid, env_file=self.env_file, transport=self.transport)
        return embed(
            texts,
            client=client,
            model=model_id,
            base_url=valid.base_url,
            role=role,
            sink=sink,
            local=valid.local_by_flag,
        )


# --- images (ADR-021 section 4; hard rules 4, 7, 9) ---

IMAGE_SECONDS = 120.0
"""The wall-clock deadline of one `draw_image`, both of its calls together."""
IMAGE_BODY_MAX = 6 * 1024 * 1024
"""The largest reply body read, before any base64 decoding."""
PNG_DATA_URL = "data:image/png;base64,"
_JPEG_URLS = ("data:image/jpeg", "data:image/jpg")
FALLBACK_STATUS = frozenset({404, 405})
"""The answers of the chat shape after which `/images/generations` is asked. A 400 is a
refusal (it can be the content filter) and is not among them, unless its body names
`images/generations` (`ImageHTTPError.hints_generations`, 11 December: Jan's local server
answers the chat shape's image request so); any other 400 would pay twice."""
HINT_READ_MAX = 4096
"""How much of a 400's body is read to look for the `images/generations` hint."""
GENERATIONS_HINT = b"images/generations"


class ImageHTTPError(EngineError):
    """An image route answered with an error status (`status`); never its body."""

    def __init__(self, status: int, hints_generations: bool = False) -> None:
        super().__init__(f"the image route answered {status}")
        self.status = status
        self.hints_generations = hints_generations


class ImageReplyError(EngineError):
    """A reply held no usable image: too large, not JSON, no PNG data URL or `b64_json`
    (a `url` is never fetched). `jpeg` when it was a JPEG data URL."""

    def __init__(self, what: str, *, jpeg: bool = False) -> None:
        super().__init__(what)
        self.jpeg = jpeg


def _image_reply(result: Any) -> AIMessage | None:
    """A JSON reply's usage as the meter reads a chat reply: the input and output tokens
    (`prompt_tokens`/`completion_tokens`, or `input_tokens`/`output_tokens`) and
    OpenRouter's own `usage.cost`. No usage: None, so the cost is decided by the URL rules
    alone (unknown unless local)."""
    usage = result.get("usage") if isinstance(result, Mapping) else None
    if not isinstance(usage, Mapping):
        return None
    tokens_in = usage.get("prompt_tokens", usage.get("input_tokens"))
    tokens_out = usage.get("completion_tokens", usage.get("output_tokens", 0))
    token_usage: dict[str, Any] = {}
    metadata: Any = None
    if (
        isinstance(tokens_in, int)
        and isinstance(tokens_out, int)
        and not isinstance(tokens_in, bool)
        and not isinstance(tokens_out, bool)
    ):
        token_usage.update(prompt_tokens=tokens_in, completion_tokens=tokens_out)
        metadata = {
            "input_tokens": tokens_in,
            "output_tokens": tokens_out,
            "total_tokens": tokens_in + tokens_out,
        }
    if "cost" in usage:
        token_usage["cost"] = usage["cost"]
    if metadata is None and not token_usage:
        return None
    return AIMessage(
        content="", usage_metadata=metadata, response_metadata={"token_usage": token_usage}
    )


def _post_json(client: Any, url: str, body: dict[str, Any], key: str) -> Any:
    """One POST through the pinned client; the reply's JSON. The body is read up to
    `IMAGE_BODY_MAX` and refused beyond it, before anything is decoded. An error status
    raises `ImageHTTPError`; the body is never kept or shown, only a 400's first
    `HINT_READ_MAX` bytes are searched for `images/generations`."""
    headers = {"Authorization": f"Bearer {key}"}
    with client.stream("POST", url, json=body, headers=headers) as resp:
        if resp.status_code >= 400:
            hint = False
            if resp.status_code == 400:
                head = b""
                for chunk in resp.iter_bytes():
                    head += chunk
                    if len(head) >= HINT_READ_MAX:
                        break
                hint = GENERATIONS_HINT in head[:HINT_READ_MAX]
            raise ImageHTTPError(resp.status_code, hint)
        declared = resp.headers.get("content-length", "")
        if declared.isdigit() and int(declared) > IMAGE_BODY_MAX:
            raise ImageReplyError("the reply is too large")
        data = bytearray()
        for chunk in resp.iter_bytes():
            data += chunk
            if len(data) > IMAGE_BODY_MAX:
                raise ImageReplyError("the reply is too large")
    try:
        return json.loads(bytes(data))
    except ValueError:
        raise ImageReplyError("the reply is not JSON") from None


def _decode(text: Any) -> bytes:
    if not isinstance(text, str) or not text:
        raise ImageReplyError("no image in the reply")
    try:
        return base64.b64decode(text, validate=True)
    except (ValueError, binascii.Error):
        raise ImageReplyError("the image is not base64") from None


def _chat_image(reply: Any) -> bytes:
    """`choices[0].message.images[0].image_url.url`, accepted only as a PNG data URL."""
    try:
        url = reply["choices"][0]["message"]["images"][0]["image_url"]["url"]
    except (KeyError, IndexError, TypeError):
        raise ImageReplyError("no image in the reply") from None
    if not isinstance(url, str):
        raise ImageReplyError("no image in the reply")
    if url.startswith(_JPEG_URLS):
        raise ImageReplyError("the image is a JPEG", jpeg=True)
    if not url.startswith(PNG_DATA_URL):
        raise ImageReplyError("the image is not a PNG data URL")  # never fetched
    return _decode(url[len(PNG_DATA_URL) :])


def _generations_image(reply: Any) -> bytes:
    """`data[0].b64_json`; a `url` alone is never fetched."""
    try:
        text = reply["data"][0]["b64_json"]
    except (KeyError, IndexError, TypeError):
        raise ImageReplyError("no image in the reply") from None
    return _decode(text)


def draw_image(
    prompt: str,
    *,
    client: Any,
    key: str,
    model: str,
    base_url: str,
    role: str,
    sink: CallSink,
    seconds: float = IMAGE_SECONDS,
    local: bool = False,
) -> bytes:
    """The one entry point for images (ADR-021 section 4, hard rule 7): the image's bytes
    as the server sent them (the caller checks they are a usable PNG).

    `client` is the pinned `httpx.Client` of `icons.image_client` (hard rule 9; no
    retries). As every model call: the budget check first (`CapReachedError`, nothing
    sent or booked), then each HTTP call under what is left of one `seconds` deadline,
    booked once whatever happens by `call_cost_at`'s URL rules. At most two calls:

    1. `POST <base>/chat/completions` with `modalities` and a 1:1 `image_config`; the image
       is `choices[0].message.images[0].image_url.url`, only as a PNG data URL;
    2. only when the first answered 404 or 405, or 400 with `images/generations` in its
       body (a local server pointing there): `POST <base>/images/generations` with
       `size` 1024x1024 and `response_format` `b64_json`; the image is `data[0].b64_json`.

    A `url` in a reply is never fetched. Every failure raises: `ImageHTTPError`,
    `ImageReplyError`, `ModelDeadlineError`, a transport error."""
    check_budget(sink)
    deadline = time.monotonic() + seconds
    root = base_url.rstrip("/")
    extra = usage_accounting(base_url)

    def call(path: str, body: dict[str, Any]) -> Any:
        left = deadline - time.monotonic()
        if left <= 0:
            raise ModelDeadlineError(f"draw_image gave no answer within {seconds:g} s")
        return _run_metered(
            lambda: _post_json(client, root + path, {**body, **extra}, key),
            model_id=model,
            base_url=base_url,
            seconds=left,
            what="draw_image",
            role=role,
            sink=sink,
            reply_of=_image_reply,
            local=local,
        )

    try:
        reply = call(
            "/chat/completions",
            {
                "model": model,
                "messages": [{"role": "user", "content": prompt}],
                "modalities": ["image", "text"],
                "image_config": {"aspect_ratio": "1:1"},
            },
        )
    except ImageHTTPError as exc:
        if exc.status not in FALLBACK_STATUS and not exc.hints_generations:
            raise
    else:
        return _chat_image(reply)
    check_budget(sink)
    reply = call(
        "/images/generations",
        {
            "model": model,
            "prompt": prompt,
            "n": 1,
            "size": "1024x1024",
            "response_format": "b64_json",
        },
    )
    return _generations_image(reply)
