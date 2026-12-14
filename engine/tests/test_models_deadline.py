"""models.py: the wall-clock deadline stops a blocking call, and the call is booked.
Adapted from Senate tests/test_model_deadline.py."""

import threading
import time
from collections.abc import Iterator

import pytest
from langchain_core.messages import AIMessage, HumanMessage

from app_factory.errors import ModelDeadlineError
from app_factory.models import call_with_deadline, invoke_model, under_deadline
from app_factory.scripted import ScriptedModels, say
from app_factory.types import ModelCallRecord

HANG_LIMIT = 5.0  # the blocked worker gives up on its own after this, if never released
DEADLINE = 0.2
MUST_RETURN_WITHIN = 1.5


class ListSink:
    def __init__(self) -> None:
        self.booked: list[ModelCallRecord] = []

    def budget(self) -> str | None:
        return None

    def book(self, call: ModelCallRecord) -> None:
        self.booked.append(call)


@pytest.fixture
def release() -> Iterator[threading.Event]:
    """An event a hung call waits on; set at the end so no worker thread outlives the test."""
    event = threading.Event()
    yield event
    event.set()


def test_hung_call_raises_deadline_error_on_time(release: threading.Event) -> None:
    started = threading.Event()

    def hang() -> str:
        started.set()
        release.wait(HANG_LIMIT)
        return "too late"

    t0 = time.monotonic()
    with pytest.raises(ModelDeadlineError) as info:
        call_with_deadline(hang, seconds=DEADLINE, what="the shaper")
    assert time.monotonic() - t0 < MUST_RETURN_WITHIN
    assert started.is_set()
    assert "the shaper" in str(info.value)
    assert "0.2 s" in str(info.value)


def test_fast_call_returns_its_value() -> None:
    assert call_with_deadline(lambda: 42, seconds=DEADLINE, what="x") == 42


def test_error_inside_the_call_propagates_unchanged() -> None:
    def boom() -> None:
        raise KeyError("inner")

    with pytest.raises(KeyError, match="inner"):
        call_with_deadline(boom, seconds=1, what="x")


def test_own_timeout_error_of_the_call_is_not_a_deadline_error() -> None:
    def times_out() -> None:
        raise TimeoutError("client read timeout")

    with pytest.raises(TimeoutError, match="client read timeout") as info:
        call_with_deadline(times_out, seconds=1, what="x")
    assert not isinstance(info.value, ModelDeadlineError)


def test_under_deadline_flag_is_set_only_inside_the_call() -> None:
    assert under_deadline() is False
    assert call_with_deadline(under_deadline, seconds=1, what="x") is True
    assert under_deadline() is False


def test_call_runs_in_another_daemon_thread() -> None:
    def where() -> tuple[int, bool]:
        current = threading.current_thread()
        return current.ident or 0, current.daemon

    ident, daemon = call_with_deadline(where, seconds=1, what="x")
    assert ident != threading.get_ident()
    assert daemon is True


def test_blocking_scripted_reply_stops_at_the_deadline_and_is_booked(
    release: threading.Event,
) -> None:
    def blocks() -> AIMessage:
        release.wait(HANG_LIMIT)
        return say("late")

    models = ScriptedModels({"builder:r0": blocks})
    sink = ListSink()
    t0 = time.monotonic()
    with pytest.raises(ModelDeadlineError, match="builder"):
        invoke_model(
            models("builder:r0", "builder"),
            [HumanMessage("hi")],
            seconds=DEADLINE,
            what="builder",
            role="builder:r0",
            sink=sink,
        )
    assert time.monotonic() - t0 < MUST_RETURN_WITHIN
    (booked,) = sink.booked
    assert booked.outcome == "deadline"
    assert booked.error == "ModelDeadlineError"
    assert booked.role == "builder:r0"
    assert booked.model_id == "scripted-builder"
    assert booked.duration_ms >= DEADLINE * 1000 * 0.9


def test_scripted_model_through_invoke_model_is_under_deadline() -> None:
    models = ScriptedModels({"shape": say("hello")})
    reply = invoke_model(
        models("shape", "light"),
        [HumanMessage("hi")],
        seconds=1,
        what="shape",
        role="shape",
        sink=ListSink(),
    )
    assert reply.content == "hello"
    assert [c.under_deadline for c in models.calls] == [True]


def test_scripted_model_called_directly_is_not_under_deadline() -> None:
    models = ScriptedModels({"shape": say("hello")})
    models("shape", "light").invoke([HumanMessage("hi")])
    assert [c.under_deadline for c in models.calls] == [False]
