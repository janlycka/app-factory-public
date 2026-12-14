"""E5 (ADR-010 section 6): the recovery set on the scripted model. Each injection (a tool
that fails once, a model call that times out, the engine killed mid-build), `recovered`,
`extra` and `start_over`, rows with exactly `RECOVERY_KEYS`.

`eval_c.run_engine_arm` is replaced by a small harness on a real `Engine` (scripted
models, `BuiltinBuilder`, a `TableChecker`), so the tool and timeout injections go through
the real engine. `eval_cases.load` and `eval_c.end_measure` fall back to fakes only while
their bodies are still `NotImplementedError` (tasks E-a, E-b). The kill injection runs the
real `factory` CLI in subprocesses on scenario `e5-kill`, which this module registers when
it is imported (the child imports it through `FACTORY_TEST_PLUGINS`).
"""

import dataclasses
import json
import os
import sys
import time
from pathlib import Path
from typing import Any

import pytest
from langchain_core.messages import AIMessage

from app_factory import config, eval_c, eval_cases, eval_recovery, scenarios
from app_factory.builder import BuiltinBuilder
from app_factory.caps import Caps
from app_factory.config import Settings
from app_factory.eval_c import Overrides
from app_factory.eval_cases import Case
from app_factory.plugs import (
    Checker,
    CheckRequest,
    FakePublisher,
    Plugs,
    ScriptedLearner,
    ScriptedReviewer,
    TableChecker,
)
from app_factory.record import Record, open_record
from app_factory.runner import Engine
from app_factory.scripted import Reply, ScriptedModels, call, say, structured
from app_factory.state import ReviewReply

TESTS_DIR = Path(__file__).resolve().parent
KILL_SCENARIO = "e5-kill"
CRITERIA = [
    {"says": "The page has a heading", "expect": [{"visible": "h1"}]},
    {"says": "The page has an output", "expect": [{"visible": "#out"}]},
]
IDEA = "A tip calculator with a secret marker zebra-idea-text."


# --- the kill scenario (registered on import, also in the child) ---


def _write(version: str) -> AIMessage:
    return call("write_file", {"path": "index.html", "content": scenarios.guard_page(version)})


def _done() -> AIMessage:
    return say("Page built.\nAssumptions:\n- one page is enough")


def _kill_scenario(data_dir: Path) -> scenarios.Scenario:
    """Round 0: write, write, write, done. The third call blocks in the first process (a
    marker file in the data folder says it has blocked once), so the harness kills the
    process after the second `build_steps` row; after the resume it goes straight on."""
    blocked = data_dir / "e5-blocked"

    def third() -> AIMessage:
        if not blocked.exists():
            blocked.touch()
            time.sleep(60)
        return _write("C")

    steps: dict[str, Reply] = {
        "builder:r0:s1": _write("A"),
        "builder:r0:s2": _write("B"),
        "builder:r0:s3": third,
        "builder:r0:s4": _done(),
    }
    return scenarios.guard_scenario(steps, TableChecker())


scenarios.SCENARIOS[KILL_SCENARIO] = _kill_scenario


# --- fakes for the other tasks' modules ---


def _models() -> ScriptedModels:
    """Every round: write the page, then claim done. Reviewer: no findings."""
    replies = scenarios.happy_replies()
    for r in range(3):
        del replies[f"builder:r{r}"]
        replies[f"builder:r{r}:s1"] = _write(f"r{r}")
        replies[f"builder:r{r}:s2"] = _done()
        replies[f"reviewer:r{r}"] = structured(ReviewReply, {"findings": []})
    return ScriptedModels(replies)


def _fake_engine_arm(
    settings: Settings, case: Case, *, overrides: Overrides | None = None
) -> dict[str, Any]:
    """`eval_c.run_engine_arm` in small: a real Engine with the overrides' models and
    checker, the spec approved with every fixed criterion and no override, the result
    accepted."""
    ov = overrides or Overrides()
    assert ov.checker is not None and ov.models is not None
    plugs = Plugs(
        builder=BuiltinBuilder(),
        checker=ov.checker,
        reviewer=ScriptedReviewer(),
        learner=ScriptedLearner(),
        publisher=FakePublisher(),
    )
    engine = Engine(settings, plugs=plugs, models=ov.models)
    started = time.monotonic()
    try:
        fixed = [{k: v for k, v in c.items() if k != "id"} for c in case.criteria]
        run_id = engine.start(case.idea, criteria=fixed)
        ids = [c["id"] for c in case.criteria]
        answer = {"decision": "approve", "overrides": [], "criteria": ids}
        view = engine.answer(run_id, "spec", answer, eval_c.EVAL_BY)
        if view.waiting_for == "result":
            view = engine.answer(run_id, "result", {"decision": "accept"}, eval_c.EVAL_BY)
        s = view.summary
        end = {"delivered": "delivered", "stopped": f"stopped:{s.stop_reason}"}.get(
            s.status, "incomplete"
        )
        return {
            "run_id": run_id,
            "end": end,
            "workspace": str(settings.workspaces_dir / run_id),
            "seconds": time.monotonic() - started,
        }
    finally:
        engine.close()


def _fake_end_measure(
    workspace: Path, criteria: list[dict[str, Any]], checker: Checker, artifacts: Path
) -> list[dict[str, Any]]:
    req = CheckRequest(
        run_id="end",
        workspace=workspace,
        round=0,
        artifacts=artifacts,
        data_dir=artifacts,
        criteria=criteria,
    )
    return list(checker.check(req)["items"])


def _fake_load(path: Path, *, require_lock: bool = True) -> tuple[list[Case], str, int]:
    from app_factory import criteria as criteria_mod

    data = json.loads(path.read_text())
    cases = [
        Case(c["id"], c["size"], c["idea"], criteria_mod.validate_fixed(c["criteria"]))
        for c in data["cases"]
    ]
    return cases, eval_cases.canonical_hash(data), data["version"]


@pytest.fixture(autouse=True)
def _seams(monkeypatch: pytest.MonkeyPatch) -> None:
    real_load = eval_cases.load
    real_end = eval_c.end_measure

    def load(path: Path, *, require_lock: bool = True) -> tuple[list[Case], str, int]:
        try:
            return real_load(path, require_lock=require_lock)
        except NotImplementedError:
            return _fake_load(path, require_lock=require_lock)

    def end_measure(
        workspace: Path, criteria: list[dict[str, Any]], checker: Checker, artifacts: Path
    ) -> list[dict[str, Any]]:
        try:
            return real_end(workspace, criteria, checker, artifacts)
        except NotImplementedError:
            return _fake_end_measure(workspace, criteria, checker, artifacts)

    monkeypatch.setattr(eval_cases, "load", load)
    monkeypatch.setattr(eval_c, "end_measure", end_measure)
    monkeypatch.setattr(eval_c, "run_engine_arm", _fake_engine_arm)


def _cases_file(tmp_path: Path, ids: tuple[str, ...] = ("s1-a",)) -> Path:
    cases = [{"id": i, "size": 1, "idea": IDEA, "criteria": CRITERIA} for i in ids]
    cases.append({"id": "s2-b", "size": 2, "idea": IDEA, "criteria": CRITERIA})
    data = {"version": 1, "cases": cases}
    path = tmp_path / "cases.json"
    path.write_text(json.dumps(data))
    path.with_suffix(".lock").write_text(eval_cases.canonical_hash(data) + "\n")
    return path


def _baseline(tmp_path: Path, case: str = "s1-a") -> Path:
    folder = tmp_path / "baseline"
    folder.mkdir()
    lines = [
        {"case": case, "arm": "engine", "error_kind": None, "calls": n, "seconds": float(n)}
        | {"input_tokens": 10 * n, "output_tokens": n}
        for n in (3, 5, 9)
    ]
    lines.append(  # not counted: a harness error, the loop arm, another case
        {"case": case, "arm": "engine", "error_kind": "harness", "calls": 1, "seconds": 1.0}
    )
    lines.append({"case": case, "arm": "loop", "error_kind": None, "calls": 99, "seconds": 9.0})
    lines.append({"case": "s1-z", "arm": "engine", "error_kind": None, "calls": 0, "seconds": 0.0})
    (folder / "runs.jsonl").write_text("".join(json.dumps(x) + "\n" for x in lines))
    return folder


def _child_overrides(**extra: Any) -> Overrides:
    from proc import BOOT  # here, not at import: the child imports this module too

    plugins = [p for p in os.environ.get("FACTORY_TEST_PLUGINS", "").split(",") if p]
    env = {
        "PYTHONPATH": str(TESTS_DIR),
        "FACTORY_TEST_PLUGINS": ",".join([*plugins, "test_m6c_e5_recovery"]),
    }
    return Overrides(
        models=_models(),
        checker=TableChecker(),
        extra={"factory_command": [sys.executable, "-c", BOOT], "factory_env": env, **extra},
    )


def _rows(folder: Path) -> list[dict[str, Any]]:
    text = (folder / "recovery.jsonl").read_text()
    return [json.loads(line) for line in text.splitlines()]


# --- the whole set ---


def test_each_injection_recovers_and_is_measured(tmp_settings: Settings, tmp_path: Path) -> None:
    settings = dataclasses.replace(tmp_settings, scenario=KILL_SCENARIO)
    folder = eval_recovery.run_recovery(
        settings,
        _cases_file(tmp_path),
        baseline_set=_baseline(tmp_path),
        overrides=_child_overrides(),
    )

    assert folder.parent == settings.data_dir / "evals" / "c"
    assert "-recovery-" in folder.name
    rows = _rows(folder)
    assert [(r["case"], r["injection"]) for r in rows] == [
        ("s1-a", "tool"),
        ("s1-a", "timeout"),
        ("s1-a", "kill"),
    ]  # size-1 cases only
    for row in rows:
        assert tuple(row) == eval_recovery.RECOVERY_KEYS
        assert row["error"] is None, row
        assert row["recovered"] is True
        assert row["complete"] is True
        assert row["end"] == "delivered"
        assert row["tokens"] is None  # the scripted model reports no usage
        # extra: against min (3 calls, 3 s) and max (9 calls, 9 s) of the normal runs
        assert row["extra_min"]["calls"] == row["calls"] - 3
        assert row["extra_max"]["calls"] == row["calls"] - 9
        assert row["extra_min"]["seconds"] == pytest.approx(row["seconds"] - 3.0, abs=0.01)
        assert row["extra_min"]["tokens"] is None
        assert row["start_over"]["tokens"] is None

    data = settings.data_dir / "evals" / "c" / folder.name / "data"
    rec = open_record(data / "factory.sqlite")
    try:
        by = {r["injection"]: r for r in rows}
        # tool: the first probe raised once (a probe that could not run); shape, overview
        # (M22) and s1 paid
        steps = rec.build_steps(by["tool"]["run_id"])
        assert steps[0]["probed"] == 1
        assert by["tool"]["start_over"]["calls"] == 3 + 5
        # timeout: the second builder call of round 0 was booked as a deadline
        calls = rec.model_calls(by["timeout"]["run_id"])
        deadline = [c for c in calls if c["outcome"] == "deadline"]
        assert [c["role"] for c in deadline] == ["builder:r0:s2"]
        assert by["timeout"]["start_over"]["calls"] == 3 + 5
        # kill: the run was killed after its second step and resumed
        kill_id = by["kill"]["run_id"]
        assert any(s.outcome == "killed" for s in rec.stages(kill_id))
        resumed = [e for e in rec.events_after(0, kill_id) if e.type == "run_resumed"]
        assert len(resumed) == 1
        assert by["kill"]["start_over"]["calls"] == 4 + 5  # shape, overview (M22), s1, s2
        assert {r["run_id"] for r in rows} <= {s.run_id for s in rec.runs()}
    finally:
        rec.close()

    write_up = (folder / "write-up.md").read_text()
    assert "| s1-a | kill |" in write_up
    assert "zebra-idea-text" not in write_up
    assert not (settings.data_dir / "factory.sqlite").exists()  # its own data folder


def test_without_a_baseline_extra_and_start_over_are_none(
    tmp_settings: Settings, tmp_path: Path
) -> None:
    folder = eval_recovery.run_recovery(
        dataclasses.replace(tmp_settings, scenario=KILL_SCENARIO),
        _cases_file(tmp_path),
        overrides=_child_overrides(),
    )
    for row in _rows(folder):
        assert row["recovered"] is True
        assert (row["extra_min"], row["extra_max"], row["start_over"]) == (None, None, None)


def test_harness_errors_are_recorded_and_three_in_a_row_stop(
    tmp_settings: Settings, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    def broken(settings: Settings, case: Case, *, overrides: Overrides | None = None) -> Any:
        raise ConnectionRefusedError("server down")

    monkeypatch.setattr(eval_c, "run_engine_arm", broken)
    fails = [sys.executable, "-c", "import sys; sys.exit(1)"]
    folder = eval_recovery.run_recovery(
        tmp_settings,
        _cases_file(tmp_path, ("s1-a", "s1-b")),
        overrides=Overrides(
            models=_models(), checker=TableChecker(), extra={"factory_command": fails}
        ),
    )
    rows = _rows(folder)
    assert [(r["case"], r["injection"]) for r in rows] == [
        ("s1-a", "tool"),
        ("s1-a", "timeout"),
        ("s1-a", "kill"),
    ]
    assert [r["error"] for r in rows[:2]] == ["ConnectionRefusedError"] * 2
    assert rows[2]["error"] is not None and "factory run" in rows[2]["error"]
    for row in rows:
        assert tuple(row) == eval_recovery.RECOVERY_KEYS
        assert row["recovered"] is False and row["run_id"] is None
    assert "harness-errors" in (folder / "write-up.md").read_text()


def test_a_non_local_live_server_is_refused(
    tmp_settings: Settings, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    @dataclasses.dataclass
    class Server:
        local: bool = False

    monkeypatch.setattr(config, "current_model_server", lambda s: (Server(), "env"))
    live = dataclasses.replace(tmp_settings, mode="live")
    with pytest.raises(ValueError, match="local"):
        eval_recovery.run_recovery(live, _cases_file(tmp_path))
    assert not (tmp_settings.data_dir / "evals").exists()


# --- the pieces ---


def test_the_tool_injection_raises_once_on_the_first_probe(tmp_path: Path) -> None:
    fired: list[str] = []
    checker = eval_recovery.FailOnceChecker(TableChecker(), lambda req: fired.append(req.run_id))

    def req(only: str | None) -> CheckRequest:
        return CheckRequest("r-1", tmp_path, 0, tmp_path, tmp_path, only=only, criteria=[])

    checker.check(req("page-opens"))  # a fixed check: passed through
    checker.check(req(None))  # a full run: passed through
    with pytest.raises(eval_recovery.InjectedToolError):
        checker.check(req("criteria"))
    assert fired == ["r-1"]
    checker.check(req("criteria"))  # only once
    assert fired == ["r-1"]


def test_the_timeout_injection_hits_only_the_second_round_0_builder_call() -> None:
    from app_factory.errors import ModelDeadlineError

    base = ScriptedModels({"builder:r0:s1": say("a"), "builder:r0:s2": say("b")})
    hits: list[int] = []
    models = eval_recovery.DeadlineModels(base, lambda: hits.append(1))
    models("shape", "light")
    models("builder:r1:s1", "builder")
    models("builder:r0:s1", "builder").invoke("x")
    second = models("builder:r0:s2", "builder").bind_tools([])
    with pytest.raises(ModelDeadlineError):
        second.invoke("x")
    assert hits == [1]
    assert models("builder:r0:s2", "builder").invoke("x").content == "b"  # once only


def test_extra_and_start_over_on_hand_made_numbers() -> None:
    normal = [
        {"calls": 3, "tokens": 300, "seconds": 30.0},
        {"calls": 5, "tokens": None, "seconds": 50.0},
        {"calls": 9, "tokens": 900, "seconds": 90.0},
    ]
    run = {"calls": 6, "tokens": 500, "seconds": 40.0}
    lo, hi = eval_recovery.extra_against(run, normal)
    assert lo == {"calls": 3, "tokens": 200, "seconds": 10.0}
    assert hi == {"calls": -3, "tokens": -400, "seconds": -50.0}  # may be negative
    upto = {"calls": 2, "tokens": 100, "seconds": 5.0}
    assert eval_recovery.start_over(upto, normal) == {"calls": 7, "tokens": 700, "seconds": 55.0}
    no_tokens = eval_recovery.start_over({**upto, "tokens": None}, normal)
    assert no_tokens is not None and no_tokens["tokens"] is None
    assert eval_recovery.extra_against(run, []) == (None, None)
    assert eval_recovery.start_over(upto, []) is None


def test_recovered_means_result_approval_or_delivery(record: Record) -> None:
    record.create_run("r-a", "x", Caps())
    record.append_event("r-a", "waiting_for_approval", "approve_spec", {"kind": "spec"})
    assert eval_recovery.recovered(record, "r-a") is False
    record.append_event("r-a", "waiting_for_approval", "approve_result", {"kind": "result"})
    assert eval_recovery.recovered(record, "r-a") is True
    record.create_run("r-b", "x", Caps())
    record.set_status("r-b", "delivered")
    assert eval_recovery.recovered(record, "r-b") is True
    record.create_run("r-c", "x", Caps())
    record.set_status("r-c", "stopped", "loop:file")
    assert eval_recovery.recovered(record, "r-c") is False
