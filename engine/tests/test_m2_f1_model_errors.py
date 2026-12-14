"""M2 fix 1, finding 1 (ADR-005 "As built (M2 fix 1)"): a live model call's HTTP timeout lies
beyond its wall-clock deadline, so a slow call ends at the deadline, not at the client's
timeout; and transient provider errors (no connection, the client's timeout, 5xx, 429) are
`ModelTransientError`, an `EngineError`, so the stage retries them within the retry cap.
400/401/403/404 are not retried and keep their class name in the record.

OpenRouter is reached only through an `httpx.MockTransport`; the local server is the stub on
127.0.0.1. No network, no key, no cost."""

from pathlib import Path

import httpx
import pytest
from langchain_core.messages import HumanMessage

from app_factory import models
from app_factory.config import ModelServer, Settings
from app_factory.errors import (
    EngineError,
    ModelDeadlineError,
    ModelTransientError,
    StructuredOutputError,
)
from app_factory.runner import Engine
from app_factory.state import ShapeReply
from app_factory.types import ModelCallRecord
from stub_openai import Recorder, StubServer, handler

OPENROUTER = "https://openrouter.ai/api/v1"
OR_SERVER = ModelServer("openrouter", OPENROUTER, "anthropic/big", "anthropic/small")


class ListSink:
    def __init__(self) -> None:
        self.booked: list[ModelCallRecord] = []

    def budget(self) -> str | None:
        return None

    def book(self, call: ModelCallRecord) -> None:
        self.booked.append(call)


@pytest.fixture
def env_file(tmp_path: Path) -> Path:
    path = tmp_path / "keys.env"
    path.write_text("OPENROUTER_API_KEY=sk-or-test-key-1\n")
    return path


def _plain(provider: models.ModelProvider, sink: ListSink, seconds: float = 10) -> str:
    reply = models.invoke_model(
        provider("shape", "light"),
        [HumanMessage("hi")],
        seconds=seconds,
        what="t",
        role="t",
        sink=sink,
    )
    return str(reply.content)


def _structured(provider: models.ModelProvider, sink: ListSink, seconds: float = 10) -> ShapeReply:
    return models.invoke_structured(
        provider("shape", "light"),
        ShapeReply,
        [HumanMessage("an idea")],
        seconds=seconds,
        what="shape",
        role="shape",
        sink=sink,
    )


# --- the client's timeout lies beyond the deadline ---


def test_the_request_timeout_exceeds_the_call_deadline(env_file: Path) -> None:
    seen: list[dict[str, float]] = []
    answer = handler(Recorder())

    def handle(request: httpx.Request) -> httpx.Response:
        seen.append(dict(request.extensions["timeout"]))
        return answer(request)

    provider = models.live_provider(
        OR_SERVER, env_file=env_file, transport=httpx.MockTransport(handle), timeout=1.0
    )
    _plain(provider, ListSink(), seconds=200)
    _structured(provider, ListSink(), seconds=300)
    assert len(seen) == 2
    assert seen[0]["read"] > 200 and seen[1]["read"] > 300


def test_a_slow_server_within_the_deadline_answers(tmp_path: Path) -> None:
    # The client's own timeout (0.3 s) is shorter than the server (1 s); the call's
    # deadline (10 s) is what counts.
    with StubServer(delay=1.0) as stub:
        server = ModelServer("custom", stub.url, "big", "small")
        provider = models.live_provider(server, env_file=tmp_path / "none.env", timeout=0.3)
        sink = ListSink()
        assert _plain(provider, sink, seconds=10) == "OK"
    assert [b.outcome for b in sink.booked] == ["ok"]


def test_a_server_slower_than_the_deadline_is_a_deadline_error(tmp_path: Path) -> None:
    with StubServer(delay=2.0) as stub:
        server = ModelServer("custom", stub.url, "big", "small")
        provider = models.live_provider(server, env_file=tmp_path / "none.env")
        sink = ListSink()
        with pytest.raises(ModelDeadlineError):
            _plain(provider, sink, seconds=0.5)
    assert [b.outcome for b in sink.booked] == ["deadline"]


# --- transient errors are retried, the others are not ---


@pytest.mark.parametrize("status", [429, 500, 502, 503])
def test_a_transient_status_is_a_model_transient_error(env_file: Path, status: int) -> None:
    transport = httpx.MockTransport(handler(Recorder(), status=status))
    provider = models.live_provider(OR_SERVER, env_file=env_file, transport=transport)
    sink = ListSink()
    with pytest.raises(ModelTransientError) as caught:
        _plain(provider, sink)
    assert isinstance(caught.value, EngineError)
    assert caught.value.status == status
    (booked,) = sink.booked
    assert booked.outcome == "error"
    assert booked.error is not None and booked.error != "ModelTransientError"


def test_a_transient_status_in_a_structured_call(env_file: Path) -> None:
    transport = httpx.MockTransport(handler(Recorder(), status=503))
    provider = models.live_provider(OR_SERVER, env_file=env_file, transport=transport)
    with pytest.raises(ModelTransientError):
        _structured(provider, ListSink())


@pytest.mark.parametrize(
    "error", [httpx.ConnectError("refused"), httpx.ReadTimeout("slow")], ids=["connect", "timeout"]
)
def test_no_connection_or_the_client_timeout_is_transient(env_file: Path, error: Exception) -> None:
    def handle(request: httpx.Request) -> httpx.Response:
        raise error

    provider = models.live_provider(
        OR_SERVER, env_file=env_file, transport=httpx.MockTransport(handle)
    )
    sink = ListSink()
    with pytest.raises(ModelTransientError) as caught:
        _plain(provider, sink)
    assert caught.value.status is None
    (booked,) = sink.booked
    assert booked.error is not None and "Error" in booked.error


@pytest.mark.parametrize(
    ("status", "name"),
    [(400, "BadRequest"), (401, "Authentication"), (403, "PermissionDenied"), (404, "NotFound")],
)
def test_client_errors_are_not_retried_and_keep_their_name(
    env_file: Path, status: int, name: str
) -> None:
    transport = httpx.MockTransport(handler(Recorder(), status=status))
    provider = models.live_provider(OR_SERVER, env_file=env_file, transport=transport)
    sink = ListSink()
    with pytest.raises(Exception) as caught:
        _plain(provider, sink)
    assert not isinstance(caught.value, EngineError)
    assert any(name in c.__name__ for c in type(caught.value).__mro__)
    (booked,) = sink.booked
    assert booked.error == type(caught.value).__name__


def test_a_structured_parse_failure_is_still_structured_output_error(env_file: Path) -> None:
    def handle(request: httpx.Request) -> httpx.Response:
        return httpx.Response(
            200,
            json={
                "id": "x",
                "object": "chat.completion",
                "created": 0,
                "model": "m",
                "choices": [
                    {
                        "index": 0,
                        "message": {"role": "assistant", "content": "no tool"},
                        "finish_reason": "stop",
                    }
                ],
            },
        )

    provider = models.live_provider(
        OR_SERVER, env_file=env_file, transport=httpx.MockTransport(handle)
    )
    with pytest.raises(StructuredOutputError):
        _structured(provider, ListSink())


# --- a stage retries a transient error (a 503, then 200) ---


def test_a_503_then_200_is_retried_by_the_stage(tmp_path: Path) -> None:
    with StubServer(statuses=[503]) as stub:
        settings = Settings.from_env(
            {
                "FACTORY_DATA_DIR": str(tmp_path / "data"),
                "FACTORY_ENV_FILE": str(tmp_path / "none.env"),
                "FACTORY_MODE": "live",
                "FACTORY_MODEL_SERVER": "custom",
                "FACTORY_MODEL_BASE_URL": stub.url,
                "FACTORY_MODEL_BUILDER": "big",
                "FACTORY_MODEL_LIGHT": "small",
            }
        )
        waits: list[float] = []
        # M24 B1: a 5xx waits 5 s before the retry; a fake wait keeps the test instant.
        engine = Engine(settings, wait=lambda seconds: waits.append(seconds) is None)
        try:
            run_id = engine.start("a todo app")
            view = engine.view(run_id)
            shape = [
                (r.attempt, r.outcome, r.error)
                for r in engine.record.stages(run_id)
                if r.stage == "shape"
            ]
        finally:
            engine.close()
        assert len(stub.seen) == 4  # shape twice, then overview (M22) and layouts (M8)
    assert view.waiting_for == "spec"
    assert shape == [(1, "failed", "ModelTransientError"), (2, "ok", None)]
    assert waits == [5.0]
