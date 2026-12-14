"""models.py: the budget check, and exactly one booked record per call with the right cost
(ADR-002 section 7, hard rules 4 and 7). Adapted from Senate tests/test_cost_meter.py and
tests/test_model_call_bound.py."""

import pytest
from langchain_core.messages import AIMessage, HumanMessage
from pydantic import BaseModel

from app_factory.errors import (
    CapReachedError,
    MeterError,
    ScriptError,
    ScriptExhaustedError,
    StructuredOutputError,
)
from app_factory.models import invoke_model, invoke_structured, model_id_of
from app_factory.scripted import ScriptedModels, call, say, structured, with_usage
from app_factory.types import ModelCallRecord

HAIKU = "anthropic/claude-haiku-5.5"
SECRET = "the-model-said-this-xyzzy"


class ListSink:
    def __init__(self, reason: str | None = None) -> None:
        self.reason = reason
        self.booked: list[ModelCallRecord] = []

    def budget(self) -> str | None:
        return self.reason

    def book(self, call: ModelCallRecord) -> None:
        self.booked.append(call)


class BrokenSink(ListSink):
    def book(self, call: ModelCallRecord) -> None:
        raise OSError("disk full")


class Verdict(BaseModel):
    ok: bool
    note: str


def _invoke(models: ScriptedModels, role: str, sink: ListSink) -> AIMessage:
    return invoke_model(
        models(role, "light"), [HumanMessage("hi")], seconds=2, what=role, role=role, sink=sink
    )


def test_scripted_call_books_zero_scripted() -> None:
    sink = ListSink()
    reply = _invoke(ScriptedModels({"shape": say("ok")}), "shape", sink)
    assert reply.content == "ok"
    (booked,) = sink.booked
    assert booked.model_dump(exclude={"at", "duration_ms"}) == {
        "role": "shape",
        "model_id": "scripted-light",
        "outcome": "ok",
        "input_tokens": None,
        "output_tokens": None,
        "cost_usd": 0.0,
        "cost_status": "scripted",
        "error": None,
        "server": "scripted",
    }
    assert booked.at.tzinfo is not None


def test_priced_id_with_usage_books_an_estimate() -> None:
    models = ScriptedModels({"shape": with_usage(say("ok"), 1000, 200)}, model_ids={"shape": HAIKU})
    sink = ListSink()
    _invoke(models, "shape", sink)
    (booked,) = sink.booked
    assert booked.model_id == HAIKU
    assert (booked.input_tokens, booked.output_tokens) == (1000, 200)
    assert booked.cost_status == "estimate"
    assert booked.cost_usd == pytest.approx((1000 * 0.10 + 200 * 0.50) / 1_000_000)


def test_reported_cost_is_booked_as_reported() -> None:
    reply = with_usage(say("ok"), 1000, 200, reported_cost_usd=0.042)
    models = ScriptedModels({"shape": reply}, model_ids={"shape": HAIKU})
    sink = ListSink()
    _invoke(models, "shape", sink)
    (booked,) = sink.booked
    assert (booked.cost_usd, booked.cost_status) == (0.042, "reported")


def test_priced_id_without_usage_is_unknown_never_zero() -> None:
    models = ScriptedModels({"shape": say("ok")}, model_ids={"shape": HAIKU})
    sink = ListSink()
    _invoke(models, "shape", sink)
    (booked,) = sink.booked
    assert booked.cost_usd is None
    assert booked.cost_status == "unknown"


def test_error_is_booked_with_its_class_name_only() -> None:
    def raises() -> AIMessage:
        raise RuntimeError(SECRET)

    models = ScriptedModels({"shape": raises}, model_ids={"shape": HAIKU})
    sink = ListSink()
    with pytest.raises(RuntimeError):
        _invoke(models, "shape", sink)
    (booked,) = sink.booked
    assert booked.outcome == "error"
    assert booked.error == "RuntimeError"
    assert SECRET not in booked.model_dump_json()
    assert (booked.cost_usd, booked.cost_status) == (None, "unknown")


def test_script_errors_are_booked_then_pass_through() -> None:
    sink = ListSink()
    with pytest.raises(ScriptExhaustedError):
        _invoke(ScriptedModels({}), "nobody", sink)
    with pytest.raises(ScriptError):
        _invoke(ScriptedModels({"shape": call("unbound_tool")}), "shape", sink)
    assert [(b.outcome, b.error) for b in sink.booked] == [
        ("error", "ScriptExhaustedError"),
        ("error", "ScriptError"),
    ]


@pytest.mark.parametrize("structured_call", [False, True])
def test_budget_reason_raises_cap_reached_without_calling_or_booking(
    structured_call: bool,
) -> None:
    models = ScriptedModels({"shape": structured(Verdict, {"ok": True, "note": "n"})})
    sink = ListSink(reason="cap:cost")
    with pytest.raises(CapReachedError) as info:
        if structured_call:
            invoke_structured(
                models("shape", "light"),
                Verdict,
                [HumanMessage("hi")],
                seconds=2,
                what="shape",
                role="shape",
                sink=sink,
            )
        else:
            _invoke(models, "shape", sink)
    assert info.value.reason == "cap:cost"
    assert models.calls == []
    assert sink.booked == []


def test_a_failing_sink_raises_meter_error_with_the_reply_kept() -> None:
    models = ScriptedModels({"shape": say("ok")})
    with pytest.raises(MeterError, match="OSError") as info:
        _invoke(models, "shape", BrokenSink())
    assert isinstance(info.value.received, AIMessage)
    assert isinstance(info.value.__cause__, OSError)


def test_a_failing_sink_after_an_error_raises_meter_error() -> None:
    def raises() -> AIMessage:
        raise RuntimeError("x")

    with pytest.raises(MeterError):
        _invoke(ScriptedModels({"shape": raises}), "shape", BrokenSink())


def test_invoke_structured_returns_the_parsed_reply_and_books_its_usage() -> None:
    reply = with_usage(structured(Verdict, {"ok": True, "note": "fine"}), 500, 50)
    models = ScriptedModels({"review": reply}, model_ids={"review": HAIKU})
    sink = ListSink()
    verdict = invoke_structured(
        models("review", "heavy"),
        Verdict,
        [HumanMessage("hi")],
        seconds=2,
        what="review",
        role="review",
        sink=sink,
    )
    assert verdict == Verdict(ok=True, note="fine")
    (booked,) = sink.booked
    assert (booked.outcome, booked.cost_status, booked.input_tokens) == ("ok", "estimate", 500)
    (recorded,) = models.calls
    assert recorded.tools == ("Verdict",)
    assert recorded.under_deadline is True


@pytest.mark.parametrize(
    "reply",
    [
        structured(Verdict, {"ok": SECRET}),
        say(SECRET),
    ],
)
def test_invalid_structured_reply_raises_without_the_reply_text(reply: AIMessage) -> None:
    models = ScriptedModels({"review": reply})
    sink = ListSink()
    with pytest.raises(StructuredOutputError) as info:
        invoke_structured(
            models("review", "heavy"),
            Verdict,
            [HumanMessage("hi")],
            seconds=2,
            what="review",
            role="review",
            sink=sink,
        )
    assert SECRET not in str(info.value)
    assert info.value.__cause__ is None
    assert "review" in str(info.value) and "Verdict" in str(info.value)
    assert len(sink.booked) == 1


def test_model_id_of_unwraps_bindings() -> None:
    models = ScriptedModels(model_ids={"shape": HAIKU})
    model = models("shape", "light")
    assert model_id_of(model) == HAIKU
    assert model_id_of(model.bind_tools([Verdict])) == HAIKU


def test_one_record_per_call_over_many_calls() -> None:
    sink = ListSink()
    models = ScriptedModels({"builder:r0": say("step")})
    for _ in range(5):
        _invoke(models, "builder:r0", sink)
    assert len(sink.booked) == 5 == len(models.calls)
