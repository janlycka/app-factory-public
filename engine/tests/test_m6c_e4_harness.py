"""E4: evaluation C's harness on the scripted model (ADR-010 sections 3-4).

A fake checker (`TableChecker`, no browser) and scripted builder replies. The cases and the
metrics are other tasks' (E-a): `eval_cases.load` and `eval_metrics.measure` / `summarize`
/ `write_up` / `regression_row` are replaced by simple fakes here, so these tests hold
against the step-0 skeletons and against the real bodies alike.

Covered: both arms (the engine's answers, the loop's stage rows, sink and callbacks, its
builder flags and step budget), the end measurement, `runs.jsonl` / `summary.json` /
write-up, smoke before full, harness errors recorded and three in a row stop, refusal of a
non-local server without a spend stop, the spend stop, the wall-clock stop, `--continue`,
interleaving, the set's own data folder, and the `factory eval c` commands.
"""

import dataclasses
import json
from collections.abc import Callable
from pathlib import Path
from typing import Any, ClassVar

import pytest
from langchain_core.messages import AIMessage

from app_factory import cli, criteria, eval_c, eval_cases, eval_metrics, eval_recovery, scenarios
from app_factory.builder import BuiltinBuilder
from app_factory.config import Settings
from app_factory.errors import ModelTransientError
from app_factory.eval_c import Overrides, SetOptions, SetRefusedError
from app_factory.eval_cases import Case
from app_factory.plugs import BuildRequest, CheckRequest, TableChecker
from app_factory.record import open_record
from app_factory.runner import Engine
from app_factory.scenarios_spec import HAPPY_SHAPE
from app_factory.scripted import Reply, ScriptedModels, call, say, structured
from app_factory.state import ReviewReply, ShapeReply

CRITERIA = criteria.validate_fixed(
    [
        {"says": "The page has a heading", "expect": [{"visible": "h1"}]},
        {"says": "No error is shown", "expect": [{"absent": ".error"}]},
    ]
)
HASH = "0123456789abcdef" * 4
PAGE = scenarios.guard_page("eval")


def _case(cid: str, size: int) -> Case:
    return Case(id=cid, size=size, idea=f"an idea for {cid}", criteria=list(CRITERIA))


CASES = [
    _case("one-a", 1),
    _case("one-b", 1),
    _case("two-a", 2),
    _case("two-b", 2),
    _case("three-a", 3),
    _case("three-b", 3),
]


class Clock:
    def __init__(self) -> None:
        self.t = 0.0

    def __call__(self) -> float:
        return self.t


@dataclasses.dataclass
class Fakes:
    measured: list[dict[str, Any]]
    clock: Clock
    on_measure: list[Callable[[], None]]


@pytest.fixture
def fakes(monkeypatch: pytest.MonkeyPatch) -> Fakes:
    """Cases and metrics replaced by fakes (E-a's bodies are not needed here)."""
    f = Fakes(measured=[], clock=Clock(), on_measure=[])

    def load(path: Path, *, require_lock: bool = True) -> tuple[list[Case], str, int]:
        return list(CASES), HASH, 1

    def measure(**kw: Any) -> dict[str, Any]:
        f.measured.append(kw)
        for hook in f.on_measure:
            hook()
        items = kw["end_items"]
        return {
            "complete": all(i["passed"] for i in items),
            "coverage": 1.0,
            "steps": len(kw["rows"]),
            "calls": len(kw["calls"]),
        }

    monkeypatch.setattr(eval_cases, "load", load)
    monkeypatch.setattr(eval_metrics, "measure", measure)
    monkeypatch.setattr(
        eval_metrics,
        "summarize",
        lambda lines, repeats=3: {"aggregates": {"lines": len(lines)}, "cases": {}, "noise": {}},
    )
    monkeypatch.setattr(eval_metrics, "write_up", lambda summary, lines: "# C\n\nno text\n")
    monkeypatch.setattr(eval_metrics, "regression_row", lambda s, p: "| a row |")
    return f


def _replies() -> dict[str, Reply]:
    replies = scenarios.happy_replies()
    for r in range(3):
        del replies[f"builder:r{r}"]
        replies[f"reviewer:r{r}"] = structured(ReviewReply, {"findings": []})
    replies["builder:r0:s1"] = call("write_file", {"path": "index.html", "content": PAGE})
    replies["builder:r0:s2"] = say("Done.\nAssumptions:\n- one page")
    return replies


def _ov(fakes: Fakes, *, checker: Any = None, replies: dict[str, Reply] | None = None) -> Overrides:
    return Overrides(
        models=ScriptedModels(replies or _replies()),
        checker=checker or TableChecker(),
        clock=fakes.clock,
    )


def _smoke(tmp_settings: Settings, tmp_path: Path, **kw: Any) -> SetOptions:
    return SetOptions(kind="smoke", cases_path=tmp_path / "cases.json", **kw)


def _full(tmp_settings: Settings, tmp_path: Path, **kw: Any) -> SetOptions:
    return SetOptions(kind="full", cases_path=tmp_path / "cases.json", **kw)


def _summary(folder: Path) -> dict[str, Any]:
    return json.loads((folder / eval_c.SUMMARY_FILE).read_text())


def _dsettings(tmp_settings: Settings) -> Settings:
    return eval_c.data_settings(tmp_settings, tmp_settings.data_dir / "evals" / "c" / "x" / "data")


def _raise_transient() -> AIMessage:
    raise ModelTransientError("model", "ConnectError")


# --- a smoke set: both arms, its own folder, results ---


def test_a_smoke_set_runs_both_arms_in_its_own_data_folder(
    tmp_settings: Settings, tmp_path: Path, fakes: Fakes
) -> None:
    folder = eval_c.run_set(tmp_settings, _smoke(tmp_settings, tmp_path), overrides=_ov(fakes))
    assert folder.parent == tmp_settings.data_dir / "evals" / "c"
    set_id = folder.name
    assert set_id.endswith("-smoke-" + HASH[:8])
    lines = eval_c.read_lines(folder)
    # the first case of each size, one repeat, both arms; arms alternate per case
    assert [(ln["case"], ln["arm"], ln["repeat"]) for ln in lines] == [
        ("one-a", "engine", 1),
        ("one-a", "loop", 1),
        ("two-a", "loop", 1),
        ("two-a", "engine", 1),
        ("three-a", "engine", 1),
        ("three-a", "loop", 1),
    ]
    for ln in lines:
        assert list(ln) == list(eval_metrics.RUN_KEYS)
        assert ln["set_id"] == set_id and ln["kind"] == "smoke"
        assert ln["error"] is None and ln["error_kind"] is None
        assert ln["complete"] is True and ln["run_id"]
        assert ln["end"] == ("delivered" if ln["arm"] == "engine" else "done")
        assert [i["passed"] for i in ln["end_items"]] == [True] * 7  # 5 fixed + 2 criteria
    summary = _summary(folder)
    assert list(summary) == [*eval_metrics.SUMMARY_KEYS, "rulebook", "change"]
    assert summary["rulebook"].startswith("demo @ ") and summary["change"] == "-"
    assert summary["set_id"] == set_id and summary["kind"] == "smoke"
    assert summary["stopped"] is None and summary["cases_hash"] == HASH
    assert summary["repeats"] == 1 and summary["arms"] == ["engine", "loop"]
    assert summary["models"] == "scripted" and summary["prompt_hash"]
    assert summary["engine_commit"] is None or len(summary["engine_commit"]) == 40
    assert summary["aggregates"] == {"lines": 6}
    assert (folder / eval_c.WRITE_UP_FILE).read_text() == "# C\n\nno text\n"
    # its own data folder: the runs never enter the normal record; the rulebook is fresh
    assert not tmp_settings.record_path.exists()
    data = folder / "data"
    record = open_record(data / "factory.sqlite")
    try:
        assert {r.run_id for r in record.runs()} == {ln["run_id"] for ln in lines}
    finally:
        record.close()
    assert sorted(p.name for p in (data / "rulebook").glob("*.md"))[0] == "demo-001.md"
    assert all((data / "workspaces" / ln["run_id"]).is_dir() for ln in lines)


def test_the_engine_arm_approves_every_fixed_criterion_and_no_override(
    tmp_settings: Settings, fakes: Fakes
) -> None:
    ds = _dsettings(tmp_settings)
    replies = _replies()
    ov = _ov(fakes, replies=replies)
    run = eval_c.run_engine_arm(ds, CASES[0], overrides=ov)
    assert run["end"] == "delivered"
    assert isinstance(ov.models, ScriptedModels)  # the override is the engine's models
    assert [c.role for c in ov.models.calls][:3] == ["shape", "overview", "builder:r0:s1"]
    assert Path(run["workspace"]).is_dir() and run["seconds"] >= 0
    engine = Engine(ds, models=ScriptedModels(_replies()))
    try:
        values = engine.state(run["run_id"]).values
        approval = values["spec_approval"]
        assert approval["overrides"] == [] and approval["by"] == eval_c.EVAL_BY
        assert [c["id"] for c in approval["criteria"]] == ["c01", "c02"]
        assert values["result_decision"]["decision"] == "accept"
        assert values["result_decision"]["by"] == eval_c.EVAL_BY
        assert [c["id"] for c in values["plan"]["criteria"]] == ["c01", "c02"]
    finally:
        engine.close()


def test_the_engine_arm_drops_proposed_overrides(tmp_settings: Settings, fakes: Fakes) -> None:
    replies = _replies()
    replies["shape"] = structured(
        ShapeReply,
        {**HAPPY_SHAPE, "overrides": [{"rule_id": "demo-001", "why": scenarios.OVERRIDE_WHY}]},
    )
    ds = _dsettings(tmp_settings)
    run = eval_c.run_engine_arm(ds, CASES[0], overrides=_ov(fakes, replies=replies))
    engine = Engine(ds, models=ScriptedModels(_replies()))
    try:
        values = engine.state(run["run_id"]).values
        assert values["spec"]["overrides"]  # shape proposed one
        assert values["spec_approval"]["overrides"] == []  # the harness kept none
    finally:
        engine.close()


# --- the loop arm ---


class SpyBuilder(BuiltinBuilder):
    made: ClassVar[list[dict[str, bool]]] = []
    reqs: ClassVar[list[BuildRequest]] = []

    def build(self, req: BuildRequest) -> dict[str, Any]:
        SpyBuilder.reqs.append(req)
        return super().build(req)


def _spy_factory(*, observe_guard: bool = False, trust_done: bool = False) -> BuiltinBuilder:
    SpyBuilder.made.append({"observe_guard": observe_guard, "trust_done": trust_done})
    return SpyBuilder(observe_guard=observe_guard, trust_done=trust_done)


@pytest.fixture
def spy() -> type[SpyBuilder]:
    SpyBuilder.made = []
    SpyBuilder.reqs = []
    return SpyBuilder


def test_the_loop_arm_has_stage_rows_sink_and_callbacks(
    tmp_settings: Settings, fakes: Fakes, spy: type[SpyBuilder]
) -> None:
    ds = _dsettings(tmp_settings)
    ov = _ov(fakes)
    ov.builder_factory = _spy_factory
    run = eval_c.run_loop_arm(ds, CASES[0], overrides=ov)
    assert run["end"] == "done"
    assert {"observe_guard": True, "trust_done": True} in spy.made
    (req,) = spy.reqs
    assert req.max_builder_calls == 60
    assert req.spec == {"title": "App", "text": CASES[0].idea}
    assert req.criteria == CRITERIA and req.round == 0 and req.findings == []
    run_id = run["run_id"]
    record = open_record(ds.record_path)
    try:
        stages = record.stages(run_id)
        assert [(s.stage, s.round, s.outcome) for s in stages] == [("build", 0, "ok")]
        calls = record.model_calls(run_id)
        assert [c["role"] for c in calls] == ["builder:r0:s1", "builder:r0:s2"]
        assert all(c["stage"] == "build" for c in calls)
        rows = record.build_steps(run_id)
        assert [r["step"] for r in rows] == [1, 2] and rows[0]["probed"] == 1
        events = [e.type for e in record.events_after(0, run_id)]
        assert events[0] == "run_started"
        assert {"stage_started", "stage_finished", "tool_call", "build_progress"} <= set(events)
        assert "done_refused" not in events
        assert record.usage(run_id).seconds >= 0
        summary = record.run(run_id)
        assert summary is not None and summary.status == "stopped"
        assert summary.stop_reason == "loop:done"
    finally:
        record.close()


def test_the_loop_accepts_a_false_claim_and_the_end_measurement_scores_it(
    tmp_settings: Settings, tmp_path: Path, fakes: Fakes
) -> None:
    checker = TableChecker(table=[frozenset({"c01"})])
    folder = eval_c.run_set(
        tmp_settings,
        _smoke(tmp_settings, tmp_path, only_cases=("one-a",), arms=("loop",)),
        overrides=_ov(fakes, checker=checker),
    )
    (line,) = eval_c.read_lines(folder)
    assert line["end"] == "done" and line["complete"] is False
    failing = [i["name"] for i in line["end_items"] if not i["passed"]]
    assert failing == [criteria.item_name("c02")]
    (kw,) = fakes.measured
    assert kw["arm"] == "loop" and kw["end"] == "done"
    assert kw["rows"][-1]["false_done"] == 1
    assert not any(e["type"] == "done_refused" for e in kw["events"])


def test_a_loop_whose_first_call_keeps_failing_is_a_harness_error(
    tmp_settings: Settings, fakes: Fakes
) -> None:
    replies = _replies()
    replies["builder:r0:s1"] = _raise_transient
    ds = _dsettings(tmp_settings)
    with pytest.raises(eval_c.HarnessError) as caught:
        eval_c.run_loop_arm(ds, CASES[0], overrides=_ov(fakes, replies=replies))
    assert caught.value.error == "cap:retries:ModelTransientError"
    record = open_record(ds.record_path)
    try:
        run_id = caught.value.run_id
        assert run_id is not None
        outcomes = [s.outcome for s in record.stages(run_id)]
        assert outcomes == ["failed", "failed", "failed"]  # 1 + max_retries (2)
    finally:
        record.close()


# --- the end measurement ---


class RecordingChecker(TableChecker):
    def __init__(self, fail_full_once: bool = False) -> None:
        super().__init__()
        self.requests: list[CheckRequest] = []
        self.fail_full_once = fail_full_once

    def check(self, req: CheckRequest) -> dict[str, Any]:
        self.requests.append(req)
        if req.only is None and self.fail_full_once:
            self.fail_full_once = False
            raise RuntimeError("the checker broke")
        return super().check(req)


def test_the_end_measurement_is_one_full_check_on_the_final_workspace(
    tmp_settings: Settings, tmp_path: Path, fakes: Fakes
) -> None:
    checker = RecordingChecker()
    folder = eval_c.run_set(
        tmp_settings,
        _smoke(tmp_settings, tmp_path, only_cases=("one-a",)),
        overrides=_ov(fakes, checker=checker),
    )
    lines = eval_c.read_lines(folder)
    for line, kw in zip(lines, fakes.measured, strict=True):
        ws = (folder / "data" / "workspaces" / line["run_id"]).resolve()
        full = [
            r
            for r in checker.requests
            if r.only is None and r.workspace.resolve() == ws and r.artifacts.name == "end"
        ]
        assert len(full) == 1
        assert full[0].criteria == CRITERIA
        assert kw["end_items"] == line["end_items"]
        assert kw["criteria"] == CRITERIA
        # the override is the run's own checker plug too (the probe), in both arms
        probes = [
            r for r in checker.requests if r.only == "criteria" and r.workspace.resolve() == ws
        ]
        assert probes, line["arm"]


def test_end_measure_returns_the_items() -> None:
    class One:
        def check(self, req: CheckRequest) -> dict[str, Any]:
            return {"passed": False, "items": [{"name": "criterion:c01", "passed": False}]}

    items = eval_c.end_measure(Path("/nowhere/r-1"), CRITERIA, One(), Path("/tmp") / "x-end")
    assert items == [{"name": "criterion:c01", "passed": False, "detail": None}]


# --- errors ---


def test_a_run_error_is_recorded_and_the_set_goes_on(
    tmp_settings: Settings, tmp_path: Path, fakes: Fakes
) -> None:
    checker = RecordingChecker(fail_full_once=True)
    folder = eval_c.run_set(
        tmp_settings, _smoke(tmp_settings, tmp_path), overrides=_ov(fakes, checker=checker)
    )
    lines = eval_c.read_lines(folder)
    assert len(lines) == 6
    assert lines[0]["error"] == "RuntimeError" and lines[0]["error_kind"] == "harness"
    assert lines[0]["run_id"] is None or lines[0]["run_id"].startswith("r-")
    assert all(ln["error"] is None for ln in lines[1:])
    assert _summary(folder)["stopped"] is None


def test_three_harness_errors_in_a_row_stop_the_set(
    tmp_settings: Settings, tmp_path: Path, fakes: Fakes
) -> None:
    replies = _replies()
    replies["shape"] = _raise_transient
    replies["builder:r0:s1"] = _raise_transient
    folder = eval_c.run_set(
        tmp_settings, _smoke(tmp_settings, tmp_path), overrides=_ov(fakes, replies=replies)
    )
    lines = eval_c.read_lines(folder)
    assert len(lines) == 3
    assert all(ln["error_kind"] == "harness" for ln in lines)
    assert all(ln["error"] == "cap:retries:ModelTransientError" for ln in lines)
    assert all(ln["run_id"] for ln in lines)
    assert _summary(folder)["stopped"] == "harness-errors"
    assert fakes.measured == []  # harness errors are recorded, not measured


# --- smoke before full; interleaving; continue ---


def test_a_full_set_needs_a_smoke_without_harness_errors(
    tmp_settings: Settings, tmp_path: Path, fakes: Fakes
) -> None:
    full = _full(tmp_settings, tmp_path, repeats=1)
    with pytest.raises(SetRefusedError):
        eval_c.run_set(tmp_settings, full, overrides=_ov(fakes))
    assert not (tmp_settings.data_dir / "evals").exists()
    eval_c.run_set(
        tmp_settings,
        _smoke(tmp_settings, tmp_path),
        overrides=_ov(fakes, checker=RecordingChecker(fail_full_once=True)),
    )
    with pytest.raises(SetRefusedError):
        eval_c.run_set(tmp_settings, full, overrides=_ov(fakes))
    eval_c.run_set(tmp_settings, _smoke(tmp_settings, tmp_path), overrides=_ov(fakes))
    folder = eval_c.run_set(tmp_settings, full, overrides=_ov(fakes))
    assert "-full-" in folder.name
    lines = eval_c.read_lines(folder)
    assert [(ln["case"], ln["arm"]) for ln in lines] == [
        (c.id, a) for c, a, _ in eval_c.run_order(CASES, ("engine", "loop"), 1)
    ]
    assert [ln["case"] for ln in lines[::2]] == [
        "one-a", "two-a", "three-a", "one-b", "two-b", "three-b",
    ]  # fmt: skip


def test_run_order_interleaves_sizes_and_alternates_arms() -> None:
    order = eval_c.run_order(CASES, ("engine", "loop"), 2)
    assert len(order) == 6 * 2 * 2
    first = [(c.id, a, r) for c, a, r in order[:12]]
    assert first == [
        ("one-a", "engine", 1), ("one-a", "loop", 1),
        ("two-a", "loop", 1), ("two-a", "engine", 1),
        ("three-a", "engine", 1), ("three-a", "loop", 1),
        ("one-b", "loop", 1), ("one-b", "engine", 1),
        ("two-b", "engine", 1), ("two-b", "loop", 1),
        ("three-b", "loop", 1), ("three-b", "engine", 1),
    ]  # fmt: skip
    assert {r for _, _, r in order[12:]} == {2}
    assert eval_c.choose_cases(CASES, "smoke", ()) == [CASES[0], CASES[2], CASES[4]]
    assert eval_c.choose_cases(CASES, "full", ("two-b",)) == [CASES[3]]
    with pytest.raises(SetRefusedError):
        eval_c.choose_cases(CASES, "full", ("nope",))


def test_the_wall_clock_stop_and_continue(
    tmp_settings: Settings, tmp_path: Path, fakes: Fakes
) -> None:
    def tick() -> None:
        fakes.clock.t += 1000.0

    fakes.on_measure.append(tick)
    options = _smoke(tmp_settings, tmp_path, hours=1500 / 3600)
    folder = eval_c.run_set(tmp_settings, options, overrides=_ov(fakes))
    lines = eval_c.read_lines(folder)
    assert len(lines) == 2
    assert _summary(folder)["stopped"] == "wall-clock"
    fakes.on_measure.clear()
    fakes.clock.t = 0.0
    again = eval_c.run_set(
        tmp_settings,
        dataclasses.replace(options, continue_id=folder.name, hours=8.0),
        overrides=_ov(fakes),
    )
    assert again == folder
    lines = eval_c.read_lines(folder)
    keys = [(ln["case"], ln["arm"], ln["repeat"]) for ln in lines]
    assert len(keys) == 6 and len(set(keys)) == 6
    assert _summary(folder)["stopped"] is None
    assert len(fakes.measured) == 6


def test_a_wall_clock_of_zero_runs_nothing(
    tmp_settings: Settings, tmp_path: Path, fakes: Fakes
) -> None:
    folder = eval_c.run_set(
        tmp_settings, _smoke(tmp_settings, tmp_path, hours=0.0), overrides=_ov(fakes)
    )
    assert eval_c.read_lines(folder) == []
    assert _summary(folder)["stopped"] == "wall-clock"


def test_continue_refuses_an_unknown_set_or_a_changed_case_file(
    tmp_settings: Settings, tmp_path: Path, fakes: Fakes, monkeypatch: pytest.MonkeyPatch
) -> None:
    with pytest.raises(SetRefusedError):
        eval_c.run_set(
            tmp_settings, _smoke(tmp_settings, tmp_path, continue_id="nope"), overrides=_ov(fakes)
        )
    folder = eval_c.run_set(
        tmp_settings, _smoke(tmp_settings, tmp_path, hours=0.0), overrides=_ov(fakes)
    )
    monkeypatch.setattr(eval_cases, "load", lambda path, require_lock=True: (CASES, "f" * 64, 1))
    with pytest.raises(SetRefusedError):
        eval_c.run_set(
            tmp_settings,
            _smoke(tmp_settings, tmp_path, continue_id=folder.name),
            overrides=_ov(fakes),
        )


# --- the model server and the spend stop ---


def _live(tmp_settings: Settings, base_url: str, server: str = "custom") -> Settings:
    env = {"FACTORY_MODEL_SERVER": server}
    if base_url:
        env["FACTORY_MODEL_BASE_URL"] = base_url
    return dataclasses.replace(tmp_settings, mode="live", model_env=env)


def test_a_server_that_is_not_local_is_refused_without_a_spend_stop(
    tmp_settings: Settings, tmp_path: Path, fakes: Fakes
) -> None:
    live = _live(tmp_settings, "", server="openrouter")
    with pytest.raises(SetRefusedError):
        eval_c.run_set(live, _smoke(tmp_settings, tmp_path), overrides=_ov(fakes))
    assert not (tmp_settings.data_dir / "evals").exists()
    # with a spend stop it starts; a stop of 0 is reached before the first run
    folder = eval_c.run_set(
        live, _smoke(tmp_settings, tmp_path, spend_stop=0.0), overrides=_ov(fakes)
    )
    assert eval_c.read_lines(folder) == []
    summary = _summary(folder)
    assert summary["stopped"] == "spend-stop"
    assert summary["server"] == {"server": "openrouter", "local": False}


def test_a_local_server_needs_no_spend_stop(
    tmp_settings: Settings, tmp_path: Path, fakes: Fakes
) -> None:
    live = _live(tmp_settings, "http://127.0.0.1:9/v1")
    folder = eval_c.run_set(
        live, _smoke(tmp_settings, tmp_path, only_cases=("one-a",)), overrides=_ov(fakes)
    )
    lines = eval_c.read_lines(folder)
    assert [ln["error"] for ln in lines] == [None, None]
    assert _summary(folder)["server"] == {"server": "custom", "local": True}
    assert "127.0.0.1" not in (folder / eval_c.SUMMARY_FILE).read_text()


def test_the_spend_stop_counts_unknown_calls_at_the_worst_case(
    tmp_settings: Settings, tmp_path: Path, fakes: Fakes
) -> None:
    unknown = {role: "anthropic/claude-haiku-5.5" for role in _replies()}
    ov = _ov(fakes)
    ov.models = ScriptedModels(_replies(), model_ids=unknown)
    live = _live(tmp_settings, "", server="openrouter")
    folder = eval_c.run_set(live, _smoke(tmp_settings, tmp_path, spend_stop=0.5), overrides=ov)
    lines = eval_c.read_lines(folder)
    assert len(lines) == 1  # one engine run books unknown calls: >= 0.50 before the next
    assert _summary(folder)["stopped"] == "spend-stop"


# --- the CLI ---


@pytest.fixture
def cli_env(tmp_settings: Settings, monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> Path:
    monkeypatch.setenv("FACTORY_DATA_DIR", str(tmp_settings.data_dir))
    docs = tmp_path / "docs-evals"
    monkeypatch.setattr(cli, "EVAL_DOCS", docs)
    return docs


def test_cli_freeze(cli_env: Path, monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    seen: list[Path] = []
    monkeypatch.setattr(eval_cases, "freeze", lambda path: seen.append(path) or HASH)
    assert cli.main(["eval", "c", "freeze", "--cases", str(tmp_path / "c.json")]) == 0
    assert seen == [tmp_path / "c.json"]


def test_cli_smoke_and_run_copy_the_write_up(
    cli_env: Path, monkeypatch: pytest.MonkeyPatch, tmp_settings: Settings, tmp_path: Path
) -> None:
    got: list[SetOptions] = []

    def fake_run_set(settings: Settings, options: SetOptions, **kw: Any) -> Path:
        got.append(options)
        folder = eval_c.set_dir(settings, f"20261205-2200-{options.kind}-01234567")
        folder.mkdir(parents=True, exist_ok=True)
        (folder / eval_c.WRITE_UP_FILE).write_text("# write-up\n")
        (folder / eval_c.SUMMARY_FILE).write_text(json.dumps({"stopped": None}))
        return folder

    monkeypatch.setattr(eval_c, "run_set", fake_run_set)
    assert cli.main(["eval", "c", "smoke", "--hours", "2"]) == 0
    assert got[0].kind == "smoke" and got[0].hours == 2.0 and got[0].spend_stop is None
    assert got[0].change == "-"
    assert (cli_env / "C-20261205-2200-smoke-01234567.md").read_text() == "# write-up\n"
    args = ["eval", "c", "run", "--repeats", "2", "--spend-stop", "1.5", "--case", "one-a"]
    args += ["--change", "stall_steps 8"]
    assert cli.main([*args, "--continue", "20261205-2200-full-01234567"]) == 0
    assert got[1].kind == "full" and got[1].repeats == 2 and got[1].spend_stop == 1.5
    assert got[1].only_cases == ("one-a",) and got[1].change == "stall_steps 8"
    assert got[1].continue_id == "20261205-2200-full-01234567"
    assert (cli_env / "C-20261205-2200-full-01234567.md").exists()


def test_cli_refuses_a_server_that_is_not_local(
    cli_env: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.setenv("FACTORY_MODE", "live")
    monkeypatch.setenv("FACTORY_MODEL_SERVER", "openrouter")
    assert cli.main(["eval", "c", "smoke"]) == cli.EXIT_REFUSED
    assert "spend-stop" in capsys.readouterr().err


def test_cli_report_and_recovery(
    cli_env: Path,
    monkeypatch: pytest.MonkeyPatch,
    tmp_settings: Settings,
    tmp_path: Path,
    fakes: Fakes,
    capsys: pytest.CaptureFixture[str],
) -> None:
    folder = eval_c.run_set(
        tmp_settings, _smoke(tmp_settings, tmp_path, hours=0.0), overrides=_ov(fakes)
    )
    assert cli.main(["eval", "c", "report", folder.name, "--previous", folder.name]) == 0
    assert (cli_env / f"C-{folder.name}.md").read_text() == "# C\n\nno text\n"
    assert "| a row |" in capsys.readouterr().out
    seen: list[dict[str, Any]] = []

    def fake_recovery(settings: Settings, cases_path: Path, **kw: Any) -> Path:
        seen.append({"cases": cases_path, **kw})
        out = eval_c.set_dir(settings, "20261205-2300-recovery-01234567")
        out.mkdir(parents=True)
        (out / eval_c.WRITE_UP_FILE).write_text("# recovery\n")
        return out

    monkeypatch.setattr(eval_recovery, "run_recovery", fake_recovery)
    assert cli.main(["eval", "c", "recovery", "--baseline", folder.name]) == 0
    assert seen[0]["baseline_set"] == folder
    assert (cli_env / "C-20261205-2300-recovery-01234567.md").read_text() == "# recovery\n"


def test_a_provider_failure_in_the_loop_is_a_harness_error() -> None:
    """Review item 3: a loop run that ends `failed` because its last builder call did not
    come back `ok` is a harness error (section 4), not a failed build."""
    failed = {"run_id": "r-1", "end": "failed"}
    calls = [
        {"role": "builder:r0:s1", "outcome": "ok"},
        {"role": "builder:r0:s2", "outcome": "deadline"},
    ]
    with pytest.raises(eval_c.HarnessError) as got:
        eval_c._loop_provider_failure("loop", failed, calls)  # pyright: ignore[reportPrivateUsage]
    assert (got.value.run_id, got.value.error) == ("r-1", "provider:deadline")
    # a failed build whose calls all came back, the engine arm, or another end: measured
    ok = [{"role": "builder:r0:s1", "outcome": "ok"}]
    eval_c._loop_provider_failure("loop", failed, ok)  # pyright: ignore[reportPrivateUsage]
    eval_c._loop_provider_failure("engine", failed, calls)  # pyright: ignore[reportPrivateUsage]
    eval_c._loop_provider_failure("loop", {**failed, "end": "done"}, calls)  # pyright: ignore[reportPrivateUsage]
