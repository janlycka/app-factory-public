"""M24 Task 2: a busy or slow model server (docs/milestones/M24.criteria.md).

B1 after a 429 the stage's retry waits (`Retry-After` capped at 60 s, else 5, 15, 30 s), after
a 5xx 5 s, after anything else not at all; the wait counts against the run's time cap and a
wait that would cross it stops the run at `cap:time` instead (hard rule 4).
B2 a request cut by the server's timeout (504, 408, a body naming a timeout) or by the
engine's deadline is recorded as "the model server timed out" in the stage's event, the stage
row and a pitch's status, never with the server's own text (hard rule 6).
B3 `caps.STOP_REASONS` lists every stop reason the engine can produce (checked by scanning the
source) and the desktop's copy in `words.dart` is the same list.

Offline: the scripted model raises the SDK's own errors; a fake clock stands in for the wait.
"""

from __future__ import annotations

import ast
import dataclasses
import importlib
import json
import pkgutil
import re
import sqlite3
from collections.abc import Iterator
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

import httpx2
import openai
import pytest
from langchain_core.messages import AIMessage

import app_factory
from app_factory import caps, guard, pitch, scenarios
from app_factory.caps import Caps
from app_factory.config import Settings
from app_factory.errors import SERVER_TIMED_OUT, ModelDeadlineError
from app_factory.runner import Engine
from app_factory.scripted import Reply, ScriptedModels
from app_factory.types import Event

ADAPTER_BODY = {
    "error": {
        "message": "Claude Code exceeded the 55-second timeout.",
        "type": "local_adapter_error",
    }
}
SERVER_TEXT = "Claude Code exceeded"
REQUEST = httpx2.Request("POST", "http://127.0.0.1:9/v1/chat/completions")
WORDS_DART = Path(__file__).resolve().parents[2] / "desktop/lib/ui/words.dart"


def status_error(
    status: int, body: dict[str, Any] | None = None, headers: dict[str, str] | None = None
) -> openai.APIStatusError:
    """The SDK's error for `status`, built as the SDK builds it (the body in the message)."""
    body = body if body is not None else {"error": {"message": "no"}}
    response = httpx2.Response(status, headers=headers or {}, json=body, request=REQUEST)
    cls: type[openai.APIStatusError] = {
        400: openai.BadRequestError,
        408: openai.APIStatusError,
        429: openai.RateLimitError,
    }.get(status, openai.InternalServerError if status >= 500 else openai.APIStatusError)
    return cls(f"Error code: {status} - {body}", response=response, body=body)


@dataclasses.dataclass
class Clock:
    """The record's clock; `wait` moves it on instead of sleeping."""

    now: datetime = datetime(2026, 12, 11, 12, 0, tzinfo=UTC)
    waits: list[float] = dataclasses.field(default_factory=list)

    def __call__(self) -> datetime:
        return self.now

    def wait(self, seconds: float) -> bool:
        self.waits.append(seconds)
        self.now += timedelta(seconds=seconds)
        return True


def failing(errors: list[Exception], then: Reply) -> Reply:
    """A reply that raises each of `errors` in turn, then gives `then`."""
    left = list(errors)

    def reply() -> AIMessage:
        if left:
            raise left.pop(0)
        return then() if callable(then) else then

    return reply


@pytest.fixture
def clock() -> Clock:
    return Clock()


def _engine(
    settings: Settings, clock: Clock, shape_errors: list[Exception], **cap_values: Any
) -> Engine:
    if cap_values:
        settings = dataclasses.replace(settings, caps=dataclasses.replace(Caps(), **cap_values))
    replies = scenarios.happy_replies()
    replies["shape"] = failing(shape_errors, replies["shape"])
    return Engine(settings, models=ScriptedModels(replies), clock=clock, wait=clock.wait)


@pytest.fixture
def run(tmp_settings: Settings, clock: Clock) -> Iterator[Any]:
    engines: list[Engine] = []

    def start(errors: list[Exception], **cap_values: Any) -> tuple[Engine, str]:
        engine = _engine(tmp_settings, clock, errors, **cap_values)
        engines.append(engine)
        try:
            run_id = engine.start("a todo app")
        except Exception:
            run_id = engine.record.runs()[0].run_id
        return engine, run_id

    yield start
    for engine in engines:
        engine.close()


def shape_rows(engine: Engine, run_id: str) -> list[tuple[str | None, str | None]]:
    return [(r.outcome, r.error) for r in engine.record.stages(run_id) if r.stage == "shape"]


def shape_finished(engine: Engine, run_id: str) -> list[dict[str, Any]]:
    events: list[Event] = engine.record.events_after(0, run_id)
    return [e.data for e in events if e.type == "stage_finished" and e.stage == "shape"]


# --- B1: the wait before the retry ---


def test_b1_a_429_waits_5_then_15_then_30_seconds(run: Any, clock: Clock) -> None:
    errors: list[Exception] = [status_error(429) for _ in range(3)]
    engine, run_id = run(errors, max_retries=3)
    assert clock.waits == [5, 15, 30]
    assert engine.view(run_id).waiting_for == "spec"
    assert [o for o, _ in shape_rows(engine, run_id)] == ["failed"] * 3 + ["ok"]
    waits: list[Any] = [d.get("wait") for d in shape_finished(engine, run_id)]
    assert [w["seconds"] for w in waits[:3]] == [5, 15, 30]
    assert all("busy" in w["why"] for w in waits[:3])
    assert waits[3] is None


@pytest.mark.parametrize(("header", "waited"), [("7", 7), ("90", 60), ("2.5", 2.5)])
def test_b1_retry_after_is_honoured_and_capped_at_60(
    run: Any, clock: Clock, header: str, waited: float
) -> None:
    engine, run_id = run([status_error(429, headers={"Retry-After": header})])
    assert clock.waits == [waited]
    assert engine.view(run_id).waiting_for == "spec"


def test_b1_a_retry_after_that_is_not_seconds_falls_back_to_5(run: Any, clock: Clock) -> None:
    run([status_error(429, headers={"Retry-After": "Wed, 21 Oct 2026 07:28:00"})])
    assert clock.waits == [5]


@pytest.mark.parametrize("status", [500, 502, 503, 504])
def test_b1_a_5xx_waits_5_seconds(run: Any, clock: Clock, status: int) -> None:
    engine, run_id = run([status_error(status), status_error(status)])
    assert clock.waits == [5, 5]
    assert engine.view(run_id).waiting_for == "spec"
    waits: list[Any] = [d.get("wait") for d in shape_finished(engine, run_id)]
    assert [w["seconds"] for w in waits[:2]] == [5, 5]


def test_b1_a_lost_connection_retries_at_once(run: Any, clock: Clock) -> None:
    engine, run_id = run([openai.APIConnectionError(request=REQUEST)])
    assert clock.waits == []
    assert engine.view(run_id).waiting_for == "spec"
    assert [o for o, _ in shape_rows(engine, run_id)] == ["failed", "ok"]


def test_b1_a_400_does_not_wait(run: Any, clock: Clock) -> None:
    engine, run_id = run([status_error(400)])
    assert clock.waits == []
    assert engine.view(run_id).summary.status == "interrupted"  # not retried, as before


def test_b1_no_wait_when_no_retry_follows(run: Any, clock: Clock) -> None:
    engine, run_id = run([status_error(503) for _ in range(3)])  # max_retries 2
    assert clock.waits == [5, 5]
    summary = engine.view(run_id).summary
    assert (summary.status, summary.stop_reason) == ("stopped", "cap:retries")


def test_b1_a_wait_that_would_cross_the_time_cap_stops_at_it(run: Any, clock: Clock) -> None:
    # The first wait (5 s) fits; the second (15 s) is longer than the 13 s left.
    engine, run_id = run([status_error(429), status_error(429)], max_seconds=18.0)
    assert clock.waits == [5]
    summary = engine.view(run_id).summary
    assert (summary.status, summary.stop_reason) == ("stopped", "cap:time")
    assert engine.record.usage(run_id).seconds <= 18.0
    last = shape_finished(engine, run_id)[-1]
    assert last["outcome"] == "failed"
    assert last["wait"]["seconds"] == 0 and last["wait"]["needed"] == 15
    events = [e.type for e in engine.record.events_after(0, run_id)]
    assert "run_stopped" in events


def test_b1_a_retry_after_beyond_the_cap_stops_without_waiting(run: Any, clock: Clock) -> None:
    engine, run_id = run([status_error(429, headers={"Retry-After": "30"})], max_seconds=10.0)
    assert clock.waits == []
    assert engine.view(run_id).summary.stop_reason == "cap:time"


def test_b1_an_interrupted_wait_leaves_the_run_resumable(
    tmp_settings: Settings, clock: Clock
) -> None:
    replies = scenarios.happy_replies()
    replies["shape"] = failing([status_error(429)], replies["shape"])
    engine = Engine(
        tmp_settings, models=ScriptedModels(replies), clock=clock, wait=lambda seconds: False
    )
    try:
        with pytest.raises(Exception):  # noqa: B017 - the run's own interruption
            engine.start("a todo app")
        run_id = engine.record.runs()[0].run_id
        assert engine.view(run_id).summary.status == "interrupted"
    finally:
        engine.close()


def test_b1_the_engine_wait_returns_early_when_the_engine_closes(tmp_settings: Settings) -> None:
    engine = Engine(tmp_settings)
    try:
        engine.ctx.stopping.set()
        assert engine.ctx.wait_for(30.0) is False  # at once, not after 30 s
    finally:
        engine.close()


# --- B2: a server timeout in plain words ---


def _stored_text(engine: Engine) -> str:
    """Everything the record holds, as text."""
    conn = sqlite3.connect(engine.settings.record_path)
    try:
        tables = [r[0] for r in conn.execute("SELECT name FROM sqlite_master WHERE type='table'")]
        return json.dumps(
            {t: [list(r) for r in conn.execute(f"SELECT * FROM {t}")] for t in tables},
            default=str,
        )
    finally:
        conn.close()


@pytest.mark.parametrize(
    "error",
    [
        status_error(504, ADAPTER_BODY),
        status_error(408, ADAPTER_BODY),
        status_error(500, {"error": {"message": "upstream request timed out"}}),
        status_error(502, {"error": {"message": "Gateway Timeout"}}),
        openai.APITimeoutError(request=REQUEST),
        ModelDeadlineError("shape gave no answer within 60 s"),
    ],
    ids=["504", "408", "500-body", "502-body", "client-timeout", "deadline"],
)
def test_b2_a_timeout_is_recorded_in_plain_words(run: Any, error: Exception) -> None:
    engine, run_id = run([error])
    assert engine.view(run_id).waiting_for == "spec"  # retried, then answered
    assert shape_rows(engine, run_id)[0] == ("failed", SERVER_TIMED_OUT)
    assert shape_finished(engine, run_id)[0]["error"] == SERVER_TIMED_OUT
    assert SERVER_TEXT not in _stored_text(engine)
    assert "55-second" not in _stored_text(engine)


def test_b2_a_plain_5xx_is_not_called_a_timeout(run: Any) -> None:
    engine, run_id = run([status_error(503)])
    assert shape_rows(engine, run_id)[0] == ("failed", "ModelTransientError")


def test_b2_a_timeout_on_every_attempt_says_so_at_the_stop(run: Any) -> None:
    engine, run_id = run([status_error(504, ADAPTER_BODY) for _ in range(3)])
    assert engine.view(run_id).summary.stop_reason == "cap:retries"
    assert [e for _, e in shape_rows(engine, run_id) if e] == [SERVER_TIMED_OUT] * 3
    assert SERVER_TEXT not in _stored_text(engine)


@pytest.mark.parametrize(
    "error",
    [status_error(504, ADAPTER_BODY), ModelDeadlineError("pitch gave no answer within 240 s")],
    ids=["504", "deadline"],
)
def test_b2_a_pitch_says_the_server_timed_out(
    tmp_settings: Settings, monkeypatch: pytest.MonkeyPatch, error: Exception
) -> None:
    from apps_helpers import deliver_new, join

    monkeypatch.setattr(pitch, "render_pages", lambda *a: pytest.fail("nothing is drawn"))
    replies = scenarios.happy_replies()
    replies["pitch"] = failing([error, error], replies["pitch"])
    engine = Engine(tmp_settings, models=ScriptedModels(replies))
    try:
        app_id, _ = deliver_new(engine)
        service = pitch.PitchService(engine)
        service.start(app_id)
        join(engine)
        status = service.status(app_id)
        assert (status["state"], status["reason"]) == ("failed", SERVER_TIMED_OUT)
        assert SERVER_TEXT not in _stored_text(engine)
    finally:
        engine.close()


# --- B3: every stop reason, listed once ---

_STOP_CALLS = {
    "CapReachedError": 0,
    "ReviewFallbackCappedError": 0,
    "OutsideStopError": 0,
    "FlutterStopError": 0,
    "GuardStopError": 1,
}
_SKIP = ("eval_", "pitch")
"""The evaluations' harnesses and the pitch (its reasons are the pitch's status, not a run's)."""


def _template(text: str) -> re.Pattern[str]:
    parts = re.split(r"\{[^}]*\}", text)
    return re.compile(".+".join(re.escape(p) for p in parts) + r"\Z")


def _listed(reason: str) -> bool:
    return any(_template(t).match(reason) for t in caps.STOP_REASONS)


def _value(node: ast.expr, module: Any) -> str | None:
    """A reason expression as text (`{}` for a value only known at run time), or None when
    it is not a constant (a variable carrying a reason made elsewhere)."""
    if isinstance(node, ast.Constant) and isinstance(node.value, str):
        return node.value
    if isinstance(node, ast.Name):
        found = vars(module).get(node.id)
        return found if isinstance(found, str) else None
    if isinstance(node, ast.Attribute) and isinstance(node.value, ast.Name):
        owner = vars(module).get(node.value.id)
        found = getattr(owner, node.attr, None) if owner is not None else None
        return found if isinstance(found, str) else None
    if isinstance(node, ast.JoinedStr):
        return "".join(v.value if isinstance(v, ast.Constant) else "{}" for v in node.values)  # type: ignore[misc]
    if (
        isinstance(node, ast.Call)
        and isinstance(node.func, ast.Attribute)
        and node.func.attr == "format"
    ):
        base = _value(node.func.value, module)
        return None if base is None else re.sub(r"\{[^}]*\}", "{}", base)
    return None


def _produced() -> list[tuple[str, str]]:
    """(module, reason) for every stop reason written in the engine's source: the reason of
    every stop error raised, every `stop_reason` put in the run's state, every `_stopped`."""
    out: list[tuple[str, str]] = []
    for info in pkgutil.iter_modules(app_factory.__path__):
        if info.name.startswith(_SKIP):
            continue
        module = importlib.import_module(f"app_factory.{info.name}")
        tree = ast.parse(Path(str(module.__file__)).read_text())
        for node in ast.walk(tree):
            reason: ast.expr | None = None
            if isinstance(node, ast.Call):
                name = getattr(node.func, "id", getattr(node.func, "attr", None))
                if name in _STOP_CALLS and len(node.args) > _STOP_CALLS[name]:
                    reason = node.args[_STOP_CALLS[name]]
                elif name == "_stopped" and len(node.args) == 2:
                    reason = node.args[1]
            elif isinstance(node, ast.Dict):
                for key, value in zip(node.keys, node.values, strict=True):
                    if isinstance(key, ast.Constant) and key.value == "stop_reason":
                        reason = value
            if reason is not None:
                text = _value(reason, module)
                if text:  # "" clears a stop (the taste cap's resume)
                    out.append((info.name, text))
            if (
                isinstance(node, ast.Constant)
                and isinstance(node.value, str)
                and re.fullmatch(r"cap:[a-z-]+", node.value)
            ):
                out.append((info.name, node.value))
    return out


def test_b3_the_scan_finds_the_known_producers() -> None:
    produced = {reason for _, reason in _produced()}
    for known in ("cap:retries", "cap:time", "refused:meter", "spec-rejected"):
        assert known in produced
    assert "criterion {} passes on an empty app" in produced
    assert "flutter: {}" in produced


def test_b3_every_reason_the_engine_produces_is_listed() -> None:
    missing = sorted({f"{m}: {r}" for m, r in _produced() if not _listed(r.replace("{}", "x"))})
    assert missing == []


def test_b3_the_caps_and_the_guard_reasons_are_listed() -> None:
    usage_reasons = ["cap:retries", "cap:steps", "cap:time", "cap:cost"]
    for reason in usage_reasons:
        assert reason in caps.STOP_REASONS
    for kind in guard.STOP_KINDS:
        assert _listed(guard.reason(kind, Caps()))
        assert _listed(guard.reason(kind, Caps(repeat_limit=7, stall_steps=11)))
    from app_factory import nodes, record, runner

    for reason in (
        record.TASTE_CAP_REASON,
        runner.NOT_APPROVED,
        nodes.METER_REFUSED,
        nodes.WORKSPACE_CHANGED,
        nodes.TESTS_CHANGED_TWICE,
    ):
        assert _listed(reason), reason


def test_b3_the_list_has_no_duplicates() -> None:
    assert len(set(caps.STOP_REASONS)) == len(caps.STOP_REASONS)


def test_b3_the_desktop_copy_is_the_same_list() -> None:
    text = WORDS_DART.read_text()
    found = re.search(r"const stopReasons = <String>\[(.*?)\];", text, re.DOTALL)
    assert found, "words.dart has no stopReasons list"
    dart = re.findall(r"'([^']*)'", found.group(1))
    assert tuple(dart) == caps.STOP_REASONS


# --- review fixes (Codex review of M24 Task 2) ---


def test_r1_the_time_left_is_measured_again_right_before_the_wait(
    run: Any, clock: Clock, monkeypatch: pytest.MonkeyPatch
) -> None:
    """5.1 s left, a 0.5 s delay while the wait is booked: 5 s no longer fits."""
    from app_factory.record import Record

    book = Record.stage_end_after

    def slow_book(self: Record, *args: Any, **kwargs: Any) -> None:
        clock.now += timedelta(seconds=0.5)
        book(self, *args, **kwargs)

    monkeypatch.setattr(Record, "stage_end_after", slow_book)
    engine, run_id = run([status_error(503)], max_seconds=5.1)
    assert clock.waits == []
    assert engine.view(run_id).summary.stop_reason == "cap:time"
    assert engine.record.usage(run_id).seconds <= 5.1


def test_r2_no_wait_and_the_real_cap_when_retries_are_off(run: Any, clock: Clock) -> None:
    engine, run_id = run(
        [status_error(429, headers={"Retry-After": "60"})], max_retries=0, max_seconds=20.0
    )
    assert clock.waits == []
    assert engine.view(run_id).summary.stop_reason == "cap:retries"


def test_r2_no_wait_when_the_step_cap_forbids_the_retry(run: Any, clock: Clock) -> None:
    engine, run_id = run([status_error(503)], max_steps=2)  # intake, shape: no third step
    assert clock.waits == []
    assert engine.view(run_id).summary.stop_reason == "cap:steps"


def test_r3_the_failed_row_is_closed_and_the_wait_counted_before_waiting(
    tmp_settings: Settings, clock: Clock
) -> None:
    seen: list[Any] = []
    engine_box: list[Engine] = []

    def crash(seconds: float) -> bool:
        engine = engine_box[0]
        run_id = engine.record.runs()[0].run_id
        seen.append((shape_rows(engine, run_id), engine.record.usage(run_id).seconds))
        raise RuntimeError("the process died during the wait")

    settings = dataclasses.replace(tmp_settings, caps=Caps(max_retries=1))
    replies = scenarios.happy_replies()
    replies["shape"] = failing([status_error(503), status_error(503)], replies["shape"])
    engine = Engine(settings, models=ScriptedModels(replies), clock=clock, wait=crash)
    engine_box.append(engine)
    try:
        with pytest.raises(RuntimeError):
            engine.start("a todo app")
        run_id = engine.record.runs()[0].run_id
        assert seen == [([("failed", "ModelTransientError")], 5.0)]
        assert shape_rows(engine, run_id) == [("failed", "ModelTransientError")]
        assert engine.view(run_id).summary.status == "interrupted"
        engine.ctx.wait = clock.wait
        engine.resume(run_id)  # the failure still counts: one retry, then cap:retries
        rows = shape_rows(engine, run_id)
        assert [o for o, _ in rows] == ["failed", "failed", "capped"]
        assert engine.view(run_id).summary.stop_reason == "cap:retries"
    finally:
        engine.close()


CANARY = "CANARY-7f3a the provider said something private"


def _checkpoint_bytes(engine: Engine) -> bytes:
    path = engine.settings.checkpoints_path
    out = b""
    for p in (path, path.with_name(path.name + "-wal")):
        if p.exists():
            out += p.read_bytes()
    return out


def test_r4_a_400_naming_a_timeout_is_a_timeout(run: Any) -> None:
    engine, run_id = run([status_error(400, {"error": {"message": "upstream request timed out"}})])
    assert engine.view(run_id).waiting_for == "spec"
    assert shape_rows(engine, run_id)[0] == ("failed", SERVER_TIMED_OUT)


def test_r4_a_provider_message_reaches_no_table_and_no_checkpoint(run: Any) -> None:
    engine, run_id = run([status_error(400, {"error": {"message": CANARY}})])
    assert engine.view(run_id).summary.status == "interrupted"
    assert "CANARY-7f3a" not in _stored_text(engine)
    assert b"CANARY-7f3a" not in _checkpoint_bytes(engine)


def test_r5_an_overview_timeout_is_recorded_in_plain_words(
    tmp_settings: Settings, clock: Clock
) -> None:
    replies = scenarios.happy_replies()
    replies["overview"] = failing([status_error(504, ADAPTER_BODY)], replies["overview"])
    engine = Engine(tmp_settings, models=ScriptedModels(replies), clock=clock, wait=clock.wait)
    try:
        run_id = engine.start("a todo app")
        events = engine.record.events_after(0, run_id)
        failed = [e.data for e in events if e.type == "overview_failed"]
        assert failed == [{"reason": SERVER_TIMED_OUT}]
        assert SERVER_TEXT not in _stored_text(engine)
    finally:
        engine.close()


def test_r_a_quota_body_with_timeout_ms_is_not_a_timeout(run: Any) -> None:
    body = {"error": {"message": "quota exceeded", "timeout_ms": 1000}}
    engine, run_id = run([status_error(429, body)])
    assert shape_rows(engine, run_id)[0] == ("failed", "ModelTransientError")
