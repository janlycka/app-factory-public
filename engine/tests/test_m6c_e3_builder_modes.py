"""E3: the built-in builder's two observe-only modes for evaluation C's `loop` arm (ADR-010
section 3), and `guard.signals`.

- `observe_guard=True`: after each step the builder records every guard kind that fires
  (`guard.signals`) in the row's `guard` column (kinds joined by `,`, in `STOP_KINDS`
  order) and never raises. It still asks `guard.check` through the module first, so the
  `off_rule11_guard` switch-off also silences the observed signals.
- `trust_done=True`: the probe runs at a claim (`builder.done_check`, through the module)
  and the row records `false_done`, but the claim is accepted and `on_refused` is not
  called.
- The defaults change nothing: `live_plugs()` and every scenario build `BuiltinBuilder`
  with both flags off.
"""

from pathlib import Path
from typing import Any

import pytest

from app_factory import builder, criteria, guard, scenarios
from app_factory.builder import BuiltinBuilder
from app_factory.caps import Caps
from app_factory.check_names import PROBE
from app_factory.errors import GuardStopError
from app_factory.guard import Call, Step, Trace
from app_factory.plugs import BuildRequest, TableChecker, live_plugs
from app_factory.scripted import ScriptedModels, call, say
from app_factory.types import ModelCallRecord

CRITERIA = criteria.validate_fixed(
    [
        {"says": "The page has a heading", "expect": [{"visible": "h1"}]},
        {"says": "No error is shown", "expect": [{"absent": ".error"}]},
    ]
)
ALL = frozenset({"c01", "c02"})
ONE = frozenset({"c01"})


class _Sink:
    def __init__(self) -> None:
        self.booked: list[ModelCallRecord] = []

    def budget(self) -> str | None:
        return None

    def book(self, call: ModelCallRecord) -> None:
        self.booked.append(call)


class _Probe:
    """A `run_check` backed by a `TableChecker` (no browser)."""

    def __init__(self, ws: Path, checker: TableChecker) -> None:
        self.ws = ws
        self.checker = checker

    def __call__(self, name: str) -> dict[str, Any]:
        from app_factory.plugs import CheckRequest

        return self.checker.check(
            CheckRequest(
                run_id="r-1",
                workspace=self.ws,
                round=0,
                artifacts=self.ws.parent,
                data_dir=self.ws.parent,
                only=name,
                criteria=CRITERIA,
            )
        )


def _page(version: str) -> str:
    return scenarios.guard_page(version)


def _write(version: str) -> Any:
    return call("write_file", {"path": "index.html", "content": _page(version)})


def _run(
    ws: Path,
    steps: list[Any],
    checker: TableChecker,
    observe_guard: bool = False,
    trust_done: bool = False,
) -> tuple[dict[str, Any], list[dict[str, Any]], list[list[str]]]:
    replies = {f"builder:r0:s{k}": reply for k, reply in enumerate(steps, start=1)}
    rows: list[dict[str, Any]] = []
    refused: list[list[str]] = []
    req = BuildRequest(
        run_id="r-1",
        workspace=ws,
        spec={"title": "App", "text": "an idea"},
        standards=[],
        findings=[],
        round=0,
        max_builder_calls=len(steps) + 2,
        models=ScriptedModels(replies),
        sink=_Sink(),
        run_check=_Probe(ws, checker),
        criteria=CRITERIA,
        on_step=rows.append,
        on_refused=refused.append,
    )
    made = BuiltinBuilder(observe_guard=observe_guard, trust_done=trust_done)
    result = made.build(req)
    return result, rows, refused


@pytest.fixture
def ws(tmp_path: Path) -> Path:
    path = tmp_path / "ws"
    path.mkdir()
    return path


# --- guard.signals on hand-made traces ---


def _w(path: str, sha: str) -> Call:
    return Call(name="write_file", args_key=sha, path=path, sha=sha, changed=True)


def _read() -> Call:
    return Call(name="read_file", args_key='{"path": "index.html"}')


def _failed_check() -> Call:
    return Call(
        name="run_check", args_key='{"name": "page-opens"}', failed_check=("page-opens", "t")
    )


def _probed(passing: frozenset[str], total: int = 3) -> Step:
    failed = tuple((n, "no") for n in ("a", "b", "c") if n not in passing)
    return Step(calls=(), passing=passing, failed=failed, total=total)


def test_signals_is_empty_on_a_healthy_trace() -> None:
    trace = Trace([Step(calls=(_w("index.html", "A"),)), Step(calls=(_read(),))])
    assert guard.signals(trace, Caps()) == []
    assert guard.signals(Trace(), Caps()) == []


def test_signals_names_each_kind_alone() -> None:
    file_loop = Trace([Step(calls=(_w("a.html", s),)) for s in "ABAB"])
    assert guard.signals(file_loop, Caps()) == ["loop:file"]
    calls = Trace([Step(calls=(_read(),)) for _ in range(3)])
    assert guard.signals(calls, Caps()) == ["loop:call"]
    stall = Trace([_probed(frozenset({"a"}))] + [_probed(frozenset({"a"})) for _ in range(6)])
    assert guard.signals(stall, Caps()) == ["stall"]


def test_signals_names_every_kind_that_fires_in_stop_order() -> None:
    # The same failed check three times is also the same call three times: both fire,
    # where `check` names only the first (`loop:check`).
    steps = [Step(calls=(_w("a.html", s),)) for s in "ABAB"]
    steps += [Step(calls=(_failed_check(),)) for _ in range(3)]
    steps += [_probed(frozenset({"a"})) for _ in range(7)]
    trace = Trace(steps)
    assert guard.signals(trace, Caps()) == ["loop:file", "loop:check", "loop:call", "stall"]
    stop = guard.check(trace, Caps())
    assert stop is not None and stop.kind == "loop:file"


def test_signals_follow_the_caps() -> None:
    calls = Trace([Step(calls=(_read(),)) for _ in range(3)])
    assert guard.signals(calls, Caps(repeat_limit=4)) == []


# --- observe_guard ---


def _kinds(row: dict[str, Any]) -> list[str]:
    return row["guard"].split(",") if row["guard"] else []


def test_observe_guard_records_every_kind_and_never_raises(ws: Path) -> None:
    # A, B, A, B: `loop:file` at step 4; then three identical reads: `loop:call` at step 7.
    steps = [_write(v) for v in "ABAB"]
    steps += [call("read_file", {"path": "index.html"}) for _ in range(3)]
    steps.append(say("Done.\nAssumptions:\n- none"))
    result, rows, _ = _run(ws, steps, TableChecker(), observe_guard=True)
    assert result["status"] == "done"
    assert [r["step"] for r in rows] == list(range(1, 9))
    assert [_kinds(r) for r in rows[:3]] == [[], [], []]
    assert _kinds(rows[3]) == ["loop:file"]
    assert _kinds(rows[6]) == ["loop:file", "loop:call"]
    assert all(r["false_done"] == 0 for r in rows)


def test_observe_guard_records_a_stall_and_goes_on(ws: Path) -> None:
    steps = [_write(f"v{k}") for k in range(1, 10)]
    steps += [say("Done."), say("Done.")]
    # c01 passes from the first probe on; c02 never does, so no new id after step 1.
    checker = TableChecker(table=[ONE])
    result, rows, _ = _run(ws, steps, checker, observe_guard=True)
    assert result["status"] == "incomplete"  # the done check still refuses twice
    first = next(r["step"] for r in rows if "stall" in _kinds(r))
    assert first == 7
    assert all("stall" in _kinds(r) for r in rows[6:10])


def test_without_observe_the_same_trace_stops(ws: Path) -> None:
    steps = [_write(v) for v in "ABAB"] + [say("Done.")]
    with pytest.raises(GuardStopError):
        _run(ws, steps, TableChecker())


def test_observe_guard_asks_guard_check_through_the_module(
    ws: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    # The `off_rule11_guard` switch-off patches `guard.check`; observe mode then sees no
    # signal either, so the switch-off stays meaningful for both modes.
    monkeypatch.setattr(guard, "check", lambda trace, caps: None)
    steps = [_write(v) for v in "ABAB"] + [say("Done.")]
    result, rows, _ = _run(ws, steps, TableChecker(), observe_guard=True)
    assert result["status"] == "done"
    assert all(r["guard"] is None for r in rows)


# --- trust_done ---


def test_trust_done_accepts_a_failing_claim_and_records_it(ws: Path) -> None:
    steps = [_write("A"), say("Done.\nAssumptions:\n- one page")]
    result, rows, refused = _run(ws, steps, TableChecker(table=[ONE]), trust_done=True)
    assert result["status"] == "done"
    assert result["assumptions"] == ["one page"]
    assert refused == []
    assert rows[-1]["tools"] == [] and rows[-1]["false_done"] == 1
    assert rows[-1]["probed"] is True
    assert rows[-1]["passing"] is not None and criteria.item_name("c02") not in rows[-1]["passing"]


def test_trust_done_on_a_passing_claim_records_no_false_done(ws: Path) -> None:
    steps = [_write("A"), say("Done.")]
    result, rows, refused = _run(ws, steps, TableChecker(table=[ALL]), trust_done=True)
    assert result["status"] == "done"
    assert refused == [] and rows[-1]["false_done"] == 0


def test_without_trust_the_same_claim_is_refused(ws: Path) -> None:
    steps = [_write("A"), say("Done."), say("Done.")]
    result, _rows, refused = _run(ws, steps, TableChecker(table=[ONE]))
    assert result["status"] == "incomplete"
    assert refused == [["c02"], ["c02"]]


def test_trust_done_calls_done_check_through_the_module(
    ws: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    seen: list[int] = []

    def fake(req: BuildRequest, probe: Any) -> list[dict[str, Any]]:
        seen.append(1)
        return [{"name": PROBE, "passed": False, "detail": "x"}]

    monkeypatch.setattr(builder, "done_check", fake)
    steps = [_write("A"), say("Done.")]
    result, rows, refused = _run(ws, steps, TableChecker(), trust_done=True)
    assert seen == [1]
    assert result["status"] == "done" and rows[-1]["false_done"] == 1 and refused == []


def test_both_modes_together(ws: Path) -> None:
    steps = [_write(v) for v in "ABAB"] + [say("Done.")]
    result, rows, refused = _run(
        ws, steps, TableChecker(table=[ONE]), observe_guard=True, trust_done=True
    )
    assert result["status"] == "done"
    assert "loop:file" in _kinds(rows[3]) and rows[-1]["false_done"] == 1 and refused == []


# --- the defaults ---


def test_the_defaults_are_off() -> None:
    b = BuiltinBuilder()
    assert (b.observe_guard, b.trust_done) == (False, False)


def test_live_plugs_use_the_defaults() -> None:
    b = live_plugs().builder
    assert isinstance(b, BuiltinBuilder)
    assert (b.observe_guard, b.trust_done) == (False, False)


def test_every_scenario_uses_the_defaults(tmp_path: Path) -> None:
    seen = 0
    for name in scenarios.SCENARIOS:
        plugs = scenarios.load(name, tmp_path).plugs
        if isinstance(plugs.builder, BuiltinBuilder):
            seen += 1
            assert (plugs.builder.observe_guard, plugs.builder.trust_done) == (False, False), name
    assert seen >= 7  # builtin and the six guard scenarios
