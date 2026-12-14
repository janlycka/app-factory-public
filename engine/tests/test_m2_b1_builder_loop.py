"""B1: the built-in builder's tool loop with scripted replies (ADR-005 sections 2, 10.8-10.10).

Steps are keyed `builder:r<n>:s<k>`; tools run in order with one `ToolMessage` each; the
final text gives the summary and the `Assumptions:` list; the step limit gives `limit`;
every step is booked through `models.invoke_model`; one `tool_call` callback per tool, with
no path and no content."""

from collections.abc import Callable
from pathlib import Path
from typing import Any

import pytest
from langchain_core.messages import AIMessage, HumanMessage, SystemMessage, ToolMessage
from langchain_core.messages.tool import invalid_tool_call

from app_factory import builder, models
from app_factory.builder import BuiltinBuilder
from app_factory.check_names import PROBE
from app_factory.errors import CapReachedError, ModelDeadlineError, ScriptExhaustedError
from app_factory.plugs import BuildRequest
from app_factory.scripted import ScriptedModels, call, calls, say
from app_factory.types import ModelCallRecord

TOOLS = ("list_files", "read_file", "write_file", "run_check")
PAGE = "<!DOCTYPE html><html><body><h1>Hi</h1></body></html>"


class ListSink:
    def __init__(self, reason_after: int | None = None) -> None:
        self.reason_after = reason_after
        self.booked: list[ModelCallRecord] = []

    def budget(self) -> str | None:
        if self.reason_after is not None and len(self.booked) >= self.reason_after:
            return "cap:cost"
        return None

    def book(self, call: ModelCallRecord) -> None:
        self.booked.append(call)


def _req(
    ws: Path,
    models_: ScriptedModels,
    *,
    sink: ListSink | None = None,
    max_calls: int = 20,
    round_: int = 0,
    findings: list[dict[str, Any]] | None = None,
    events: list[tuple[str, str, int]] | None = None,
    run_check: Callable[[str], dict[str, Any]] | None = None,
    repeat_limit: int | None = None,
) -> BuildRequest:
    extra: dict[str, Any] = {}
    if repeat_limit is not None:
        extra["repeat_limit"] = repeat_limit  # repeated calls are not what the test is about
    if events is not None:
        extra["on_tool"] = lambda tool, outcome, ms, facts=None: events.append((tool, outcome, ms))
    # A checker whose probe passes: these tests are about the loop, not the done check
    # (ADR-009; the done check's refusals are tested in test_rule11_done.py).
    extra["run_check"] = run_check or (lambda name: {"passed": True, "items": []})
    return BuildRequest(
        run_id="r-20261204-0a0b0c",
        workspace=ws,
        spec={"title": "Todo", "text": "A todo list page.", "questions": []},
        standards=["Use semantic HTML."],
        findings=findings or [],
        round=round_,
        max_builder_calls=max_calls,
        models=models_,
        sink=sink or ListSink(),
        **extra,
    )


@pytest.fixture
def ws(tmp_path: Path) -> Path:
    path = tmp_path / "ws"
    path.mkdir()
    return path


def test_three_steps_tools_in_order_summary_and_assumptions(ws: Path) -> None:
    events: list[tuple[str, str, int]] = []
    script = ScriptedModels(
        {
            "builder:r0:s1": call("write_file", {"path": "index.html", "content": PAGE}),
            "builder:r0:s2": calls(("list_files", {}), ("read_file", {"path": "index.html"})),
            "builder:r0:s3": say(
                "Wrote a page.\nAssumptions:\n- one page is enough\n- no storage\nnot a bullet"
            ),
        }
    )
    sink = ListSink()
    result = BuiltinBuilder().build(_req(ws, script, sink=sink, events=events))

    assert result["status"] == "done"
    assert result["summary"].startswith("Wrote a page.")
    assert result["assumptions"] == ["one page is enough", "no storage"]
    assert result["files"] == ["index.html"]
    assert (ws / "index.html").read_text() == PAGE

    assert [c.role for c in script.calls] == ["builder:r0:s1", "builder:r0:s2", "builder:r0:s3"]
    for c in script.calls:
        assert c.slot == "builder"
        assert c.tools == TOOLS
        assert c.under_deadline
    assert [b.role for b in sink.booked] == [c.role for c in script.calls]
    assert all(b.outcome == "ok" for b in sink.booked)

    third = script.calls[2].messages
    assert isinstance(third[0], SystemMessage)
    assert isinstance(third[1], HumanMessage)
    tool_msgs = [m for m in third if isinstance(m, ToolMessage)]
    assert len(tool_msgs) == 3
    ais = [m for m in third if isinstance(m, AIMessage)]
    expected_ids = [tc["id"] for ai in ais for tc in ai.tool_calls]
    assert [m.tool_call_id for m in tool_msgs] == expected_ids
    assert "index.html" in str(tool_msgs[1].content)  # list_files
    assert "<h1>Hi</h1>" in str(tool_msgs[2].content)  # read_file

    assert [(t, o) for t, o, _ in events] == [
        ("write_file", "ok"),
        ("list_files", "ok"),
        ("read_file", "ok"),
    ]
    assert all(isinstance(ms, int) and ms >= 0 for _, _, ms in events)


def test_step_limit_gives_status_limit(ws: Path) -> None:
    script = ScriptedModels(
        {f"builder:r1:s{k}": call("list_files", {"path": "."}) for k in range(1, 6)}
    )
    sink = ListSink()
    result = BuiltinBuilder().build(
        _req(ws, script, sink=sink, max_calls=3, round_=1, repeat_limit=10)
    )
    assert result["status"] == "limit"
    assert isinstance(result["summary"], str) and result["summary"]
    assert result["assumptions"] == []
    assert [c.role for c in script.calls] == ["builder:r1:s1", "builder:r1:s2", "builder:r1:s3"]
    assert len(sink.booked) == 3


def test_summary_and_assumptions_are_bounded(ws: Path) -> None:
    lines = "\n".join(f"- {'x' * 300} {i}" for i in range(15))
    # M18: the report keeps up to 12,000 characters, with assumptions still at 10 x 200.
    script = ScriptedModels({"builder:r0:s1": say("y" * 13_000 + "\nAssumptions:\n" + lines)})
    result = BuiltinBuilder().build(_req(ws, script))
    assert result["status"] == "done"
    assert len(result["summary"]) == 12_000
    assert result["summary"] == "y" * (12_000 - len("… (cut)")) + "… (cut)"
    assert len(result["assumptions"]) == 10
    assert all(len(a) <= 200 for a in result["assumptions"])


def test_write_file_content_is_not_kept_in_history(ws: Path) -> None:
    script = ScriptedModels(
        {
            "builder:r0:s1": call("write_file", {"path": "index.html", "content": PAGE}),
            "builder:r0:s2": say("done"),
        }
    )
    BuiltinBuilder().build(_req(ws, script))
    second = script.calls[1].messages
    ai = next(m for m in second if isinstance(m, AIMessage))
    assert ai.tool_calls[0]["args"] == {
        "path": "index.html",
        "content": f"<{len(PAGE)} characters written>",
    }
    assert PAGE not in "".join(str(m.content) for m in second)
    assert "<h1>" not in str(ai.additional_kwargs)


def test_first_message_has_blocks_and_lists_workspace_files(ws: Path) -> None:
    (ws / "old.html").write_text("x")
    (ws / ".git").mkdir()
    (ws / ".git" / "HEAD").write_text("x")
    script = ScriptedModels({"builder:r2:s1": say("done")})
    findings = [{"rule_id": "R-001", "what": "no heading", "reason": "a page needs one"}]
    BuiltinBuilder(system_prompt="SYSTEM-PLACEHOLDER").build(
        _req(ws, script, round_=2, findings=findings)
    )
    system, human = script.calls[0].messages[:2]
    assert system.content == "SYSTEM-PLACEHOLDER"
    text = str(human.content)
    for tag in ("spec", "standards", "findings", "files"):
        assert f"<{tag}>" in text and f"</{tag}>" in text
    assert "A todo list page." in text
    assert "Use semantic HTML." in text
    assert "R-001" in text and "no heading" in text and "a page needs one" in text
    assert "old.html" in text
    assert ".git" not in text


def test_round_zero_has_no_findings_block(ws: Path) -> None:
    script = ScriptedModels({"builder:r0:s1": say("done")})
    BuiltinBuilder().build(_req(ws, script))
    assert "<findings>" not in str(script.calls[0].messages[1].content)


def test_invalid_tool_call_is_refused_and_the_loop_continues(ws: Path) -> None:
    events: list[tuple[str, str, int]] = []
    bad = AIMessage(
        content="",
        invalid_tool_calls=[
            invalid_tool_call(
                name="write_file", args='{"path": "a.html", "con', id="bad1", error="json"
            )
        ],
    )
    script = ScriptedModels({"builder:r0:s1": bad, "builder:r0:s2": say("done")})
    result = BuiltinBuilder().build(_req(ws, script, events=events))
    assert result["status"] == "done"
    second = script.calls[1].messages
    tool_msgs = [m for m in second if isinstance(m, ToolMessage)]
    assert len(tool_msgs) == 1
    assert tool_msgs[0].tool_call_id == "bad1"
    assert str(tool_msgs[0].content).startswith("refused")
    assert events and events[0][1] == "refused"
    assert list(ws.iterdir()) == []


def test_unknown_tool_name_is_refused(ws: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """The scripted model refuses to script an unbound tool, so the reply is patched in
    after the call."""
    events: list[tuple[str, str, int]] = []
    script = ScriptedModels({"builder:r0:s1": say("x"), "builder:r0:s2": say("done")})
    real = models.invoke_model
    n = {"k": 0}

    def invoke(*args: Any, **kwargs: Any) -> AIMessage:
        reply = real(*args, **kwargs)
        n["k"] += 1
        if n["k"] == 1:
            return AIMessage(
                content="",
                tool_calls=[
                    {"name": "shell-xyzzy", "args": {"cmd": "ls"}, "id": "u1", "type": "tool_call"}
                ],
            )
        return reply

    monkeypatch.setattr(models, "invoke_model", invoke)
    result = BuiltinBuilder().build(_req(ws, script, events=events))
    assert result["status"] == "done"
    tool_msgs = [m for m in script.calls[1].messages if isinstance(m, ToolMessage)]
    assert len(tool_msgs) == 1
    assert str(tool_msgs[0].content).startswith("refused")
    assert "shell-xyzzy" not in str(tool_msgs[0].content)
    assert events[0][1] == "refused"
    assert "shell-xyzzy" not in str(events)


def test_model_error_after_first_step_ends_with_failed_and_keeps_files(ws: Path) -> None:
    def boom() -> AIMessage:
        raise ModelDeadlineError("builder gave no answer within 1 s")

    script = ScriptedModels(
        {
            "builder:r0:s1": call("write_file", {"path": "index.html", "content": PAGE}),
            "builder:r0:s2": boom,
        }
    )
    sink = ListSink()
    result = BuiltinBuilder().build(_req(ws, script, sink=sink))
    assert result["status"] == "failed"
    assert result["files"] == ["index.html"]
    assert (ws / "index.html").is_file()
    assert [b.outcome for b in sink.booked] == ["ok", "deadline"]


def test_model_error_at_first_step_propagates(ws: Path) -> None:
    def boom() -> AIMessage:
        raise ModelDeadlineError("builder gave no answer within 1 s")

    script = ScriptedModels({"builder:r0:s1": boom})
    with pytest.raises(ModelDeadlineError):
        BuiltinBuilder().build(_req(ws, script))


def test_cap_reached_propagates(ws: Path) -> None:
    script = ScriptedModels({f"builder:r0:s{k}": call("list_files", {}) for k in range(1, 4)})
    sink = ListSink(reason_after=1)
    with pytest.raises(CapReachedError):
        BuiltinBuilder().build(_req(ws, script, sink=sink))
    assert len(sink.booked) == 1


def test_script_errors_are_not_swallowed(ws: Path) -> None:
    script = ScriptedModels({"builder:r0:s1": call("list_files", {})})
    with pytest.raises(ScriptExhaustedError):
        BuiltinBuilder().build(_req(ws, script))


def test_builder_calls_get_their_deadline(ws: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    seen: list[float] = []
    real = models.invoke_model

    def invoke(*args: Any, **kwargs: Any) -> AIMessage:
        seen.append(kwargs["seconds"])
        return real(*args, **kwargs)

    monkeypatch.setattr(models, "invoke_model", invoke)
    script = ScriptedModels({"builder:r0:s1": say("done")})
    BuiltinBuilder().build(_req(ws, script))
    monkeypatch.setenv("FACTORY_BUILDER_CALL_SECONDS", "7")
    BuiltinBuilder().build(_req(ws, script))
    assert seen == [builder.BUILDER_CALL_SECONDS, 7.0]
    assert builder.BUILDER_CALL_SECONDS == 180.0


def test_tool_events_hold_no_path_and_no_content(ws: Path) -> None:
    events: list[tuple[str, str, int]] = []
    script = ScriptedModels(
        {
            "builder:r0:s1": calls(
                ("write_file", {"path": "secret-name.html", "content": "secret-content"}),
                ("write_file", {"path": "../secret-out.html", "content": "secret-content"}),
                ("run_check", {"name": "index-exists"}),
            ),
            "builder:r0:s2": say("done"),
        }
    )
    BuiltinBuilder().build(
        _req(ws, script, events=events, run_check=lambda n: {"passed": True, "detail": ""})
    )
    assert [(t, o) for t, o, _ in events] == [
        ("write_file", "ok"),
        ("write_file", "refused"),
        ("run_check", "ok"),
    ]
    assert "secret" not in str(events)


# --- M2 fix 1, finding 2 (hard rule 4): at most 10 tool calls per step; the budget is
# checked before each check ---


def test_at_most_ten_tool_calls_per_step(ws: Path) -> None:
    events: list[tuple[str, str, int]] = []
    checks: list[str] = []
    script = ScriptedModels(
        {
            "builder:r0:s1": calls(*[("run_check", {"name": "index-exists"})] * 15),
            "builder:r0:s2": say("done"),
        }
    )

    def run_check(name: str) -> dict[str, Any]:
        checks.append(name)
        return {"passed": True, "detail": "ok"}

    BuiltinBuilder().build(_req(ws, script, events=events, run_check=run_check, repeat_limit=20))
    # the ten the step ran, then the done check's probe (ADR-009 section 6)
    assert checks == ["index-exists"] * builder.MAX_TOOL_CALLS_PER_STEP + [PROBE]
    assert builder.MAX_TOOL_CALLS_PER_STEP == 10
    results = [m for m in script.calls[1].messages if isinstance(m, ToolMessage)]
    assert len(results) == 15  # every call gets an answer
    refused = [str(m.content) for m in results[10:]]
    assert refused == ["refused: tool: at most 10 tool calls per step"] * 5
    assert [o for _, o, _ in events] == ["ok"] * 10 + ["refused"] * 5


def test_the_budget_is_checked_before_each_check(ws: Path) -> None:
    checks: list[str] = []

    class TimeSink(ListSink):
        def budget(self) -> str | None:
            return "cap:time" if len(checks) >= 2 else None

    script = ScriptedModels(
        {
            "builder:r0:s1": calls(*[("run_check", {"name": "page-opens"})] * 5),
            "builder:r0:s2": say("done"),
        }
    )

    def run_check(name: str) -> dict[str, Any]:
        checks.append(name)
        return {"passed": True, "detail": "ok"}

    with pytest.raises(CapReachedError) as caught:
        BuiltinBuilder().build(_req(ws, script, sink=TimeSink(), run_check=run_check))
    assert caught.value.reason == "cap:time"
    assert len(checks) == 2


def test_a_reply_with_thinking_blocks_is_kept_whole() -> None:
    """ADR-008 As-built: Anthropic may refuse a turn whose earlier assistant message was
    edited next to its signed thinking blocks, so such a reply goes back unchanged."""
    from app_factory.builder import _for_history

    reply = AIMessage(
        content=[
            {"type": "thinking", "thinking": "", "signature": "sig"},
            {"type": "text", "text": "writing"},
        ],
        tool_calls=[
            {"name": "write_file", "args": {"path": "index.html", "content": PAGE}, "id": "t1"}
        ],
    )
    kept = _for_history(reply)
    assert kept.tool_calls[0]["args"]["content"] == PAGE
    assert kept.content == reply.content
