"""Evaluation C's harness (ADR-010 sections 3-4): the two arms, the end measurement, the
set (smoke, full), its own data folder, errors, stops, results.

- **Own data folder.** A set lives in `<data>/evals/c/<set-id>/`: `set.json` (its facts,
  written at the start), `runs.jsonl` (one line per run, keys `eval_metrics.RUN_KEYS`),
  `summary.json` (`SUMMARY_KEYS`), `write-up.md`, and `data/`, the set's own data folder
  (record, checkpoints, workspaces, the demo rulebook seeded fresh). The model server is
  the normal one: `.env`, and the desktop's `model-settings.json` copied in when there is
  one, so the set uses the server `factory settings` reports.
- **Arms.** `engine`: a normal run with the case's fixed criteria; the harness approves
  the spec with every criterion and no override, and accepts the result (`by: eval-c`).
  `loop`: one build stage, no graph, with `BuiltinBuilder(observe_guard=True,
  trust_done=True)`, wired as `nodes.build` wires the builder.
- **End measurement.** After every run, one full check with the criteria on the final
  workspace: the only source of `complete` and `coverage`.
- **Errors and stops.** A run's exception is recorded in its line (`error` = a class name,
  `error_kind: harness`) and the set goes on; three in a row stop it. A provider failure
  that used up the retries is a harness error, not a failed build. The set stops on its
  wall-clock (`hours`) and its spend stop, and refuses to start in live mode on a server
  that is not local unless a spend stop is given.
- Leftover Chromium processes of a run are reaped after it (the `FACTORY_TEST_MARK`
  method of `tests/proc.py`).

Metrics, summaries and write-ups come from `eval_metrics`, cases from `eval_cases`, both
called through their modules.

Version 2 (ADR-016 sections 4-5): a smoke takes one build case of each size present and
one guard case; `builder_model` refuses a set whose resolved builder model differs; a
continued set refuses changed models; the smoke-before-full check keys on the cases hash
and the models; `set.json` records the case file (`cases_file`).

Outside builders (ADR-017 section 11): `SetOptions.builder` names the builder (`native`,
`opencode`, `claude-code`). The engine arm approves the spec with it and
`builder_warning_shown: true` (the harness is the person here). The loop arm is one
`OutsideBuilder(trust_done=True, observe_guard=True, max_invocations=1)` attempt: one
invocation, exit 0 taken as done, the probe still recording a false claim. `set.json`
records `builder`, `builder_version` (the program's `--version` line) and `caps` (an
outside set runs on the settings' caps, which may raise the cost cap; a native set on the
defaults, as before). The builder is keyed like the models: the smoke check, `--continue`
and the regression reading (`eval_metrics`) treat another builder like another model. A
set refuses to start or go on when its builder is not available.

Phone apps (ADR-019 section 17.2): a case file with `"target": "flutter-android"` is run
only by an outside builder (`--builder native`, or none, is refused) on a ready Flutter kit
(`FlutterKit.ready`; else refused with `flutter: <first missing item>`). The engine arm
approves with the target too. The loop arm first makes the skeleton (`FlutterKit.prepare`)
and writes the generated criteria file (`flutter_target.generate`, `protect`), then one
trusted invocation; nothing is restored (its probes get no protected copy) and the
protected files it changed are counted in `tests_changed`. The end measure puts the
protected files back as the run's copy holds them (the generated file included), then
runs the kit's full check; `complete` needs every item. A smoke takes the first case only.
`set.json` records `target`; the caps are the target's (`caps.for_target`), and the set's
data folder keeps the Flutter settings (`flutter_home`, the SDK settings, the caps), so a
set needs no setup of its own.
"""

import contextlib
import dataclasses
import hashlib
import json
import os
import secrets
import shutil
import signal
import subprocess
import time
from collections.abc import Callable, Iterable
from dataclasses import dataclass, field
from datetime import UTC, datetime
from pathlib import Path
from typing import Any, Literal, cast

from app_factory import caps as caps_mod
from app_factory import (
    config,
    eval_cases,
    eval_metrics,
    flutter_target,
    nodes,
    outside_builder,
    prompts,
    runner,
)
from app_factory.builder import BuiltinBuilder
from app_factory.caps import Caps
from app_factory.config import Settings
from app_factory.errors import (
    CapReachedError,
    EngineError,
    GuardStopError,
    MeterError,
    OutsideStopError,
)
from app_factory.eval_cases import Case
from app_factory.eval_metrics import Arm
from app_factory.models import LiveModels, ModelProvider
from app_factory.plugs import BuildRequest, Checker, CheckRequest, Plugs, live_plugs
from app_factory.record import Record, open_record, to_iso, utc_now
from app_factory.state import RunState

Kind = Literal["smoke", "full", "recovery"]
PHONE_WEB = "web-small"
"""The default build target (`criteria.WEB`); `flutter_target.TARGET` is the phone's."""
EVAL_BY = "eval-c"
HARNESS_ERRORS_IN_A_ROW = 3

LOOP_CALLS_FACTOR = 3
"""The loop's step budget: `3 * caps.max_builder_calls` (60, the engine's most over its
three rounds)."""
PROVIDER_ERRORS = frozenset(
    {
        "ModelTransientError",
        "ModelDeadlineError",
        "APIConnectionError",
        "APITimeoutError",
        "ConnectError",
        "ConnectTimeout",
        "ConnectionError",
        "ConnectionRefusedError",
    }
)
"""Stage errors that mean the model server failed, not the build (ADR-010 section 4)."""
MARK = "FACTORY_TEST_MARK"
"""Every process a run starts inherits this variable (`config.child_env` passes it on,
Playwright to Chromium), so the harness finds the run's leftover Chromium."""
SET_FILE = "set.json"
RUNS_FILE = "runs.jsonl"
SUMMARY_FILE = "summary.json"
WRITE_UP_FILE = "write-up.md"
SET_FACTS = (
    "set_id",
    "kind",
    "started_at",
    "engine_commit",
    "tree_clean",
    "cases_hash",
    "cases_version",
    "cases_file",
    "prompt_hash",
    "models",
    "server",
    "arms",
    "repeats",
    "only_cases",
    "rulebook",
    "change",
    "builder",
    "builder_version",
    "caps",
    "target",
)
"""`set.json`. `summary.json` has `eval_metrics.SUMMARY_KEYS`, then `rulebook` and
`change` (read by `eval_metrics.regression_row`)."""


class SetRefusedError(Exception):
    """A set that may not start or go on: names the reason, never idea or model text."""


class HarnessError(Exception):
    """A run that failed for a reason outside the build (a provider failure, a harness
    bug): `run_id` (or None) and `error`, a class name or a fixed reason."""

    def __init__(self, run_id: str | None, error: str) -> None:
        super().__init__(error)
        self.run_id = run_id
        self.error = error


@dataclass
class SetOptions:
    kind: Kind
    cases_path: Path
    arms: tuple[Arm, ...] = ("engine", "loop")
    repeats: int = 3
    hours: float = 8.0
    spend_stop: float | None = None
    continue_id: str | None = None
    only_cases: tuple[str, ...] = ()
    """Empty: every case (smoke: the first build case of each size and the first guard
    case)."""
    change: str = "-"
    """The one change this set measures, for the regression table (`-`: the baseline)."""
    builder_model: str | None = None
    """`--builder-model NAME`: the set refuses to start or go on unless the resolved
    builder model (`models.builder` of the facts) equals it (ADR-016 section 4)."""
    builder: str | None = None
    """`--builder NAME` (ADR-017 section 11). None: `native` for a new set, the set's own
    builder for `--continue`."""


@dataclass
class Overrides:
    """Test seams: what a scripted test puts in place of the live pieces."""

    models: ModelProvider | None = None
    checker: Checker | None = None
    builder_factory: Callable[..., Any] | None = None
    clock: Callable[[], float] | None = None
    extra: dict[str, Any] = field(default_factory=dict)
    flutter: Any = None
    """The Flutter kit (`plugs.FlutterKit`) in place of the live one."""


def set_dir(settings: Settings, set_id: str) -> Path:
    """`<data>/evals/c/<set-id>/` (holds `runs.jsonl`, `summary.json`, and `data/`, the
    set's own data folder with its record, workspaces and rulebook)."""
    return settings.data_dir / "evals" / "c" / set_id


# --- pieces ---


def _clock(ov: Overrides) -> Callable[[], float]:
    return ov.clock or time.monotonic


def default_builder(**flags: bool) -> BuiltinBuilder:
    """The live builder (`live_plugs()`'s), with the loop arm's flags when given."""
    return BuiltinBuilder(prompts.BUILDER_SYSTEM, **flags)


def _plugs(ov: Overrides, **flags: bool) -> Plugs:
    """The live plugs with the builder made by the factory (flags only for the loop) and
    the test's checker, if any."""
    base = live_plugs()
    make = ov.builder_factory or default_builder
    return dataclasses.replace(
        base,
        builder=make(**flags),
        checker=ov.checker or base.checker,
        flutter=ov.flutter or base.flutter,
    )


def _checker(ov: Overrides) -> Checker:
    return ov.checker or live_plugs().checker


def _kit(ov: Overrides) -> Any:
    """The Flutter kit: the test's, else the live one."""
    return ov.flutter or live_plugs().flutter


def set_caps(settings: Settings, builder: str = "native", target: str = PHONE_WEB) -> Caps:
    """A set's run caps: the defaults for `native` (as before ADR-017); the settings' own
    for an outside builder (ADR-017 section 6.2: an unpinned outside set may need
    `FACTORY_MAX_COST_USD` raised, knowingly); for a phone app raised to the settings'
    Flutter caps (`caps.for_target`, ADR-019 section 10). Recorded in `set.json`."""
    base = Caps() if builder == "native" else settings.caps
    return caps_mod.for_target(
        base,
        target,
        max_seconds=settings.flutter_max_seconds,
        max_cost_usd=settings.flutter_max_cost_usd,
    )


def data_settings(
    settings: Settings, data: Path, builder: str = "native", target: str = PHONE_WEB
) -> Settings:
    """Settings for a set's own data folder `data`: every path under it, the same env file,
    mode, scenario and model server, the caps of `set_caps`, no ideas from the phone, no
    layouts (`FACTORY_LAYOUTS=off`, ADR-014 section 2), no precedents (ADR-015 section 4).
    The desktop's model-server settings file is copied in (it holds no key). The outside
    builders' programs and OpenCode's provider name are kept, and the Flutter settings
    (`flutter_home`, the SDK and Java settings, the Flutter caps; ADR-019 section 4.1), so
    a set uses the factory's one Flutter folder."""
    base = Settings.for_data_dir(data, env_file=settings.env_file)
    data.mkdir(parents=True, exist_ok=True)
    own = settings.model_settings_path
    if own.is_file() and not base.model_settings_path.exists():
        shutil.copyfile(own, base.model_settings_path)
        os.chmod(base.model_settings_path, 0o600)
    return dataclasses.replace(
        base,
        scenario=settings.scenario,
        mode=settings.mode,
        caps=set_caps(settings, builder, target),
        model_env=dict(settings.model_env),
        opencode_bin=settings.opencode_bin,
        claude_code_bin=settings.claude_code_bin,
        opencode_provider=settings.opencode_provider,
        flutter_home=settings.flutter_home,
        flutter_sdk=settings.flutter_sdk,
        android_home=settings.android_home,
        java_home=settings.java_home,
        flutter_max_seconds=settings.flutter_max_seconds,
        flutter_max_cost_usd=settings.flutter_max_cost_usd,
        layouts=False,  # ADR-014 section 2: the engine arm makes the calls it always made
        precedents=False,  # ADR-015 section 4: no library, no embedding call
    )


def put_back(workspace: Path, protected: dict[str, Any], test_text: str) -> list[str]:
    """Before a phone app's end measure (ADR-019 section 17.2): each protected file as the
    run's copy holds it (one protected as absent removed), and the criteria test file as
    generated from the case's criteria. Never follows a link. Returns the names put back.
    Not `flutter_target.check_protected`: the measure must not depend on the guard."""
    root = workspace.resolve()
    wanted: dict[str, str | None] = {
        rel: (entry or {}).get("text") for rel, entry in protected.items()
    }
    wanted[flutter_target.CRITERIA_TEST] = test_text
    out: list[str] = []
    for rel, text in wanted.items():
        have = flutter_target.read_file(root, rel)
        if text is None:
            path = root / rel
            if os.path.lexists(path) and not path.is_dir():
                path.unlink()
                out.append(rel)
            continue
        if have != text.encode("utf-8"):
            flutter_target.write_file(root, rel, text)
            out.append(rel)
    return out


def changed_protected(workspace: Path, protected: dict[str, Any]) -> list[str]:
    """The protected files that differ from the run's copy (changed, deleted, or one
    protected as absent that appeared); nothing is restored."""
    root = workspace.resolve()
    out: list[str] = []
    for rel, entry in protected.items():
        text = (entry or {}).get("text")
        have = flutter_target.read_file(root, rel)
        if text is None:
            if os.path.lexists(root / rel):
                out.append(rel)
        elif have is None or hashlib.sha256(have).hexdigest() != (entry or {}).get("sha256"):
            out.append(rel)
    return out


def end_measure(
    workspace: Path,
    criteria: list[dict[str, Any]],
    checker: Checker,
    artifacts: Path,
    *,
    target: str = PHONE_WEB,
    protected: dict[str, Any] | None = None,
    settings: Settings | None = None,
) -> list[dict[str, Any]]:
    """One full check run with the criteria on the final workspace: its items. A phone
    app's (`checker` is then the Flutter kit) first gets its protected files and the
    generated criteria file put back (`put_back`). `settings` (the set's) go in the
    request, so the Flutter kit never falls back to the environment's (close-out S9)."""
    artifacts.mkdir(parents=True, exist_ok=True)
    phone = target == flutter_target.TARGET
    if phone:
        put_back(workspace, protected or {}, flutter_target.generate(list(criteria)))
    result = checker.check(
        CheckRequest(
            run_id=workspace.name,
            workspace=workspace,
            round=0,
            artifacts=artifacts,
            data_dir=artifacts,
            only=None,
            criteria=list(criteria),
            target=target,
            protected=dict(protected or {}) if phone else {},
            settings=settings,
        )
    )
    return [
        {
            "name": str(i.get("name", "")),
            "passed": i.get("passed") is True,
            "detail": i.get("detail"),
        }
        for i in result.get("items") or []
        if isinstance(i, dict)
    ]


def _error_name(exc: BaseException) -> str:
    return type(exc).__name__


def proposals(criteria: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """A case's criteria without their ids, as `Engine.start` takes them (it sets the same
    ids, `c01`..., in the same order)."""
    return [{k: v for k, v in c.items() if k != "id"} for c in criteria]


def _engine_end(engine: runner.Engine, run_id: str) -> str:
    """How an engine run ended; `HarnessError` when a provider failure used up a stage's
    retries (on shape, the first model stage, or with provider errors only)."""
    view = engine.view(run_id)
    status, reason = view.summary.status, view.summary.stop_reason
    if status == "delivered":
        return "delivered"
    if status == "stopped":
        if reason == "cap:retries" and view.stages:
            last = view.stages[-1]
            errors = [
                s.error or ""
                for s in view.stages
                if (s.stage, s.round) == (last.stage, last.round) and s.outcome == "failed"
            ]
            if last.stage == "shape" or (errors and all(e in PROVIDER_ERRORS for e in errors)):
                raise HarnessError(run_id, "cap:retries:" + (errors[-1] if errors else "unknown"))
        return f"stopped:{reason}"
    return "incomplete"


def spec_answer(
    pending: dict[str, Any], builder: str = "native", target: str = PHONE_WEB
) -> dict[str, Any]:
    """The harness's spec approval: every proposed criterion, no override, and for an
    outside builder the builder with `builder_warning_shown: true` (the harness is the
    person here); for a phone app its target (ADR-019 section 17.2)."""
    answer: dict[str, Any] = {
        "decision": "approve",
        "overrides": [],
        "criteria": runner.proposed_criteria(pending),
    }
    if builder != "native":
        answer["builder"] = builder
        answer["builder_warning_shown"] = True
    if target != PHONE_WEB:
        answer["target"] = target
    return answer


def run_engine_arm(
    settings: Settings,
    case: Case,
    *,
    overrides: Overrides | None = None,
    builder: str = "native",
    target: str = PHONE_WEB,
) -> dict[str, Any]:
    """One `engine` run in the set's data folder (`settings` already points there).
    Returns `{"run_id", "end", "workspace", "seconds"}`, and for a phone app `protected`
    (the run's copy) and `tests_restored` (`nodes.protected_changes`); raises on a harness
    error."""
    ov = overrides or Overrides()
    clock = _clock(ov)
    engine = runner.Engine(settings, plugs=_plugs(ov), models=ov.models)
    run_id: str | None = None
    try:
        before = {r.run_id for r in engine.runs()}
        started = clock()
        try:
            run_id = engine.start(case.idea, criteria=proposals(case.criteria))
            view = engine.view(run_id)
            while view.waiting_for is not None:
                if view.waiting_for == "spec":
                    answer = spec_answer(view.pending or {}, builder, target)
                else:
                    answer = {"decision": "accept"}
                view = engine.answer(run_id, view.waiting_for, answer, EVAL_BY)
        except HarnessError:
            raise
        except Exception as exc:
            if run_id is None:
                new = [r.run_id for r in engine.runs() if r.run_id not in before]
                run_id = new[0] if new else None
            raise HarnessError(run_id, _error_name(exc)) from exc
        seconds = clock() - started
        end = _engine_end(engine, run_id)
        values = engine.state(run_id).values
        workspace = values.get("workspace") or str(settings.workspaces_dir / run_id)
        out = {"run_id": run_id, "end": end, "workspace": str(workspace), "seconds": seconds}
        if target == flutter_target.TARGET:
            state = cast(RunState, values)
            out["protected"] = nodes.protected_of(state)
            out["tests_restored"] = nodes.protected_changes(state)
        return out
    finally:
        engine.close()


def _loop_models(engine: runner.Engine, run_id: str) -> ModelProvider:
    models = engine.models
    if isinstance(models, LiveModels):
        return models.for_run(engine.record.model_server(run_id))
    return models


def _stage_event(record: Record, run_id: str, kind: str, data: dict[str, Any]) -> None:
    record.append_event(run_id, kind, "build", data)


def _loop_finish(
    record: Record, run_id: str, attempt: int, outcome: Any, started: float, error: str | None
) -> None:
    record.stage_finished(run_id, "build", 0, attempt, outcome, error)
    row = next(
        (
            s
            for s in record.stages(run_id)
            if (s.stage, s.round, s.attempt) == ("build", 0, attempt)
        ),
        None,
    )
    _stage_event(
        record,
        run_id,
        "stage_finished",
        {
            "round": 0,
            "attempt": attempt,
            "duration_ms": max(0, round((time.monotonic() - started) * 1000)),
            "outcome": outcome,
            "cost_usd": row.cost_usd if row else 0.0,
            "unknown_calls": row.unknown_calls if row else 0,
            "error": error,
        },
    )


def _loop_build(
    settings: Settings,
    engine: runner.Engine,
    run_id: str,
    case: Case,
    builder: Any,
    checker: Checker,
    target: str = PHONE_WEB,
    protected: dict[str, Any] | None = None,
) -> str:
    """The loop's one build stage, retried like the engine's stage on an `EngineError`
    (a model failure at step 1). Returns how it ended. On a phone app `checker` is the
    Flutter kit, whose probes get no protected copy (the loop arm restores nothing), while
    the builder's request holds it for its message."""
    record = engine.record
    run_caps = record.caps(run_id)
    workspace = (settings.workspaces_dir / run_id).resolve()
    artifacts = settings.artifacts_dir / run_id
    criteria = list(case.criteria)
    models = _loop_models(engine, run_id)
    last_error = "unknown"
    while True:
        reason = caps_mod.check_caps(run_caps, record.usage(run_id), "build", 0)
        if reason == "cap:retries":
            raise HarnessError(run_id, f"cap:retries:{last_error}")
        attempt = record.stage_started(run_id, "build", 0)
        _stage_event(record, run_id, "stage_started", {"round": 0, "attempt": attempt})
        started = time.monotonic()
        if reason is not None:
            _loop_finish(record, run_id, attempt, "capped", started, None)
            return f"stopped:{reason}"
        sink = record.sink(run_id, "build", 0, attempt)

        def run_check(name: str) -> dict[str, Any]:
            """One named check on this workspace, as `nodes.build` wires it."""
            artifacts.mkdir(parents=True, exist_ok=True)
            return checker.check(
                CheckRequest(
                    run_id=run_id,
                    workspace=workspace,
                    round=0,
                    artifacts=artifacts,
                    data_dir=settings.data_dir,
                    only=name,
                    criteria=criteria,
                    target=target,
                    settings=settings,
                )
            )

        def on_tool(tool: str, outcome: str, ms: int, facts: dict[str, Any] | None = None) -> None:
            record.append_event(
                run_id,
                "tool_call",
                "build",
                {"tool": tool, "outcome": outcome, "duration_ms": ms, **(facts or {})},
            )

        def on_step(row: dict[str, Any], attempt: int = attempt) -> None:
            record.add_build_step(run_id, "build", 0, attempt, row)

        def on_refused(failing: list[str]) -> None:
            record.append_event(run_id, "done_refused", "build", {"failing": list(failing)})

        def room() -> tuple[float, float]:
            """The run's time and cost left, as `nodes.build` gives it (ADR-017 4.3)."""
            usage = record.usage(run_id)
            unknown = usage.unknown_calls * caps_mod.UNKNOWN_CALL_WORST_USD
            charged = usage.cost_known_usd + unknown
            return run_caps.max_seconds - usage.seconds, run_caps.max_cost_usd - charged

        req = BuildRequest(
            run_id=run_id,
            workspace=workspace,
            spec={"title": "App", "text": case.idea},
            standards=[],
            findings=[],
            round=0,
            max_builder_calls=LOOP_CALLS_FACTOR * run_caps.max_builder_calls,
            stall_steps=run_caps.stall_steps,
            repeat_limit=run_caps.repeat_limit,
            models=models,
            sink=sink,
            run_check=run_check,
            on_tool=on_tool,
            criteria=criteria,
            failed_checks=[],
            on_step=on_step,
            on_refused=on_refused,
            room=room,
            target=target,
            protected=dict(protected or {}),
            artifacts=artifacts,
        )
        try:
            result = builder.build(req)
        except CapReachedError as exc:
            _loop_finish(record, run_id, attempt, "capped", started, _error_name(exc))
            return f"stopped:{exc.reason}"
        except MeterError as exc:
            _loop_finish(record, run_id, attempt, "failed", started, _error_name(exc))
            return "stopped:refused:meter"
        except OutsideStopError as exc:  # the program went missing, or a dirty workspace
            _loop_finish(record, run_id, attempt, "failed", started, _error_name(exc))
            return f"stopped:{exc.reason}"
        except GuardStopError as exc:  # not in observe mode; kept for a plain builder
            _loop_finish(record, run_id, attempt, "failed", started, _error_name(exc))
            return f"stopped:{exc.reason}"
        except EngineError as exc:
            last_error = _error_name(exc)
            _loop_finish(record, run_id, attempt, "failed", started, last_error)
            continue
        except Exception as exc:
            _loop_finish(record, run_id, attempt, "failed", started, _error_name(exc))
            raise
        _loop_finish(record, run_id, attempt, "ok", started, None)
        status = str(result.get("status"))
        return status if status in ("done", "limit", "failed", "incomplete") else "failed"


def loop_builder(settings: Settings, ov: Overrides, name: str) -> Any:
    """The loop arm's builder. `native`: the factory's builder with `observe_guard` and
    `trust_done`. An outside builder (ADR-017 section 11): one `OutsideBuilder` attempt of
    one invocation, exit 0 taken as done (the probe still records a false claim), the
    guard observing only. Its program is found now; not found is a harness error."""
    if name == "native":
        return (ov.builder_factory or default_builder)(observe_guard=True, trust_done=True)
    program = outside_builder.find(name, settings)
    if program is None:
        raise HarnessError(None, outside_builder.NOT_FOUND.format(name=name))
    server = config.current_model_server(settings)[0] if settings.mode == "live" else None
    return outside_builder.OutsideBuilder(
        name,
        program,
        settings,
        server=server,
        trust_done=True,
        observe_guard=True,
        max_invocations=1,
    )


def run_loop_arm(
    settings: Settings,
    case: Case,
    *,
    overrides: Overrides | None = None,
    builder: str = "native",
    target: str = PHONE_WEB,
) -> dict[str, Any]:
    """One `loop` run, as `run_engine_arm`. A phone app's workspace first gets the
    skeleton and the generated criteria file; after the build, `tests_changed` counts the
    protected files that differ from that copy (none is restored)."""
    ov = overrides or Overrides()
    clock = _clock(ov)
    plug = loop_builder(settings, ov, builder)
    engine = runner.Engine(settings, plugs=_plugs(ov), models=ov.models)
    run_id: str | None = None
    try:
        record = engine.record
        server = None
        if settings.mode == "live":
            server = config.current_model_server(settings)[0].to_dict()
        run_id = runner.free_run_id(record)
        record.create_run(run_id, case.idea, settings.caps, model_server=server)
        record.append_event(run_id, "run_started", None, {"source": EVAL_BY})
        workspace = settings.workspaces_dir / run_id
        workspace.mkdir(parents=True, exist_ok=True)
        phone = target == flutter_target.TARGET
        protected: dict[str, Any] = {}
        started = clock()
        try:
            if phone:
                _kit(ov).prepare(workspace, settings, artifacts=settings.artifacts_dir / run_id)
                text = flutter_target.generate(list(case.criteria))
                protected = flutter_target.protect(workspace, text)
            checker = _kit(ov) if phone else _checker(ov)
            end = _loop_build(settings, engine, run_id, case, plug, checker, target, protected)
        except HarnessError:
            record.set_status(run_id, "stopped", "harness-error")
            raise
        except Exception as exc:
            record.set_status(run_id, "stopped", "harness-error")
            raise HarnessError(run_id, _error_name(exc)) from exc
        seconds = clock() - started
        reason = end[len("stopped:") :] if end.startswith("stopped:") else f"loop:{end}"
        record.set_status(run_id, "stopped", reason)
        record.append_event(
            run_id, "run_finished", None, {"outcome": end}, dedupe_key=f"{run_id}:finished"
        )
        out = {
            "run_id": run_id,
            "end": end,
            "workspace": str(workspace.resolve()),
            "seconds": seconds,
        }
        if phone:
            out["protected"] = protected
            out["tests_changed"] = len(changed_protected(workspace, protected))
        return out
    finally:
        engine.close()


# --- the set ---


def _git(*args: str) -> str | None:
    try:
        done = subprocess.run(
            ["git", *args],
            cwd=config.REPO_ROOT,
            capture_output=True,
            text=True,
            timeout=30,
            check=False,
        )
    except (OSError, subprocess.SubprocessError):
        return None
    return done.stdout if done.returncode == 0 else None


def engine_commit() -> tuple[str | None, bool | None]:
    """`git rev-parse HEAD` and whether the tree is clean (None when git cannot say)."""
    head = _git("rev-parse", "HEAD")
    status = _git("status", "--porcelain")
    return (head.strip() if head else None), (None if status is None else status.strip() == "")


def prompt_hash() -> str:
    """sha256 of `prompts.py` (ADR-010 section 8)."""
    return hashlib.sha256(Path(prompts.__file__).read_bytes()).hexdigest()


def _server_facts(settings: Settings) -> tuple[Any, dict[str, Any]]:
    """(models, server) for the summary: never a URL or a key."""
    if settings.mode != "live":
        return "scripted", {"server": "scripted", "local": True}
    server = config.current_model_server(settings)[0]
    return (
        {"builder": server.builder_model, "light": server.light_model},
        {"server": server.server, "local": server.local},
    )


def builder_model_of(models: Any) -> str | None:
    """The builder model in a set's `models` fact (`scripted` in scripted mode)."""
    if isinstance(models, dict):
        value = models.get("builder")
        return None if value is None else str(value)
    return None if models is None else str(models)


def check_builder_model(models: Any, wanted: str | None) -> None:
    """`--builder-model`: refuse unless the resolved builder model equals it."""
    if wanted is None:
        return
    have = builder_model_of(models)
    if have != wanted:
        raise SetRefusedError(
            f"the resolved builder model is {have or 'unknown'}, not {wanted}"
            " (check FACTORY_MODEL_BUILDER and the model settings file)"
        )


def _cases_file(path: Path) -> str:
    """The case file's path for `set.json`: relative to the repository when inside it."""
    resolved = path.resolve()
    try:
        return str(resolved.relative_to(config.REPO_ROOT.resolve()))
    except ValueError:
        return str(resolved)


def check_server(settings: Settings, spend_stop: float | None) -> None:
    """Refuse a live set on a server that is not local (as `factory settings` says) unless
    a spend stop is given (ADR-010 section 4). Scripted mode costs nothing."""
    if settings.mode != "live" or spend_stop is not None:
        return
    if not config.current_model_server(settings)[0].local:
        raise SetRefusedError("the model server is not local: give --spend-stop USD")


GUARD_ORDER = 99
"""Guard cases are their own bucket in the run order, after the sizes."""


def _bucket(case: Case) -> int:
    return GUARD_ORDER if case.expect == "stop" else case.size


def run_order(
    cases: Iterable[Case], arms: tuple[Arm, ...], repeats: int
) -> list[tuple[Case, Arm, int]]:
    """Sizes interleaved (the first case of each size, then the second ...; guard cases
    as one more bucket), all cases, then the next repeat; the arm that goes first
    alternates from one case to the next."""
    chosen = list(cases)
    sizes = sorted({_bucket(c) for c in chosen})
    by_size = {s: [c for c in chosen if _bucket(c) == s] for s in sizes}
    interleaved = [
        by_size[s][i]
        for i in range(max((len(v) for v in by_size.values()), default=0))
        for s in sizes
        if i < len(by_size[s])
    ]
    out: list[tuple[Case, Arm, int]] = []
    n = 0
    for repeat in range(1, repeats + 1):
        for case in interleaved:
            order = arms if n % 2 == 0 else tuple(reversed(arms))
            out.extend((case, arm, repeat) for arm in order)
            n += 1
    return out


def choose_cases(
    cases: list[Case], kind: Kind, only: tuple[str, ...], target: str = PHONE_WEB
) -> list[Case]:
    """`only` (file order; an unknown id is refused), else every case, or for a smoke the
    first build case of each size and the first guard case (ADR-016 section 5); a phone
    file's smoke is its first case (ADR-019 section 17.2)."""
    if only:
        known = {c.id for c in cases}
        unknown = [i for i in only if i not in known]
        if unknown:
            raise SetRefusedError("unknown case id: " + ", ".join(unknown))
        return [c for c in cases if c.id in only]
    if kind == "smoke" and target == flutter_target.TARGET:
        return list(cases[:1])
    if kind == "smoke":
        first: dict[int, Case] = {}
        for c in cases:
            first.setdefault(_bucket(c), c)
        return [first[s] for s in sorted(first)]
    return list(cases)


def read_lines(folder: Path) -> list[dict[str, Any]]:
    path = folder / RUNS_FILE
    if not path.is_file():
        return []
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line]


def _append_line(folder: Path, line: dict[str, Any]) -> None:
    with (folder / RUNS_FILE).open("a", encoding="utf-8") as f:
        f.write(json.dumps(line, ensure_ascii=False) + "\n")
        f.flush()
        os.fsync(f.fileno())


def _write_json(path: Path, data: Any) -> None:
    tmp = path.with_name(f".{path.name}.tmp")
    tmp.write_text(json.dumps(data, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    os.replace(tmp, path)


def _smoke_passed(
    settings: Settings, cases_hash: str, models: Any, builder: str = "native"
) -> bool:
    """The latest smoke set on these cases, these models and this builder finished with
    no harness error and no stop."""
    root = settings.data_dir / "evals" / "c"
    if not root.is_dir():
        return False
    smokes = []
    for folder in sorted(root.iterdir()):
        facts = folder / SET_FILE
        if not facts.is_file():
            continue
        data = json.loads(facts.read_text(encoding="utf-8"))
        if (
            data.get("kind") == "smoke"
            and data.get("cases_hash") == cases_hash
            and data.get("models") == models
            and builder_of(data) == builder
        ):
            smokes.append(folder)
    if not smokes:
        return False
    latest = smokes[-1]
    summary = latest / SUMMARY_FILE
    if not summary.is_file():
        return False
    if json.loads(summary.read_text(encoding="utf-8")).get("stopped") is not None:
        return False
    lines = read_lines(latest)
    return bool(lines) and not any(line.get("error_kind") == "harness" for line in lines)


def _new_set_id(settings: Settings, kind: Kind, cases_hash: str) -> str:
    """`<YYYYMMDD-HHMM>-<kind>-<cases hash[:8]>` (UTC); `-2`, `-3` ... when a set of the
    same minute exists."""
    base = f"{datetime.now(UTC):%Y%m%d-%H%M}-{kind}-{cases_hash[:8]}"
    set_id, n = base, 1
    while set_dir(settings, set_id).exists():
        n += 1
        set_id = f"{base}-{n}"
    return set_id


def _spent(dsettings: Settings) -> float:
    """Known cost plus unknown calls at the worst case, over every run of the set."""
    if not dsettings.record_path.exists():
        return 0.0
    record = open_record(dsettings.record_path)
    try:
        return sum(
            r.cost_known_usd + r.unknown_calls * caps_mod.UNKNOWN_CALL_WORST_USD
            for r in record.runs()
        )
    finally:
        record.close()


def _events(record: Record, run_id: str) -> list[dict[str, Any]]:
    out: list[dict[str, Any]] = []
    after = 0
    while True:
        batch = record.events_after(after, run_id, limit=500)
        if not batch:
            return out
        out.extend({"type": e.type, "stage": e.stage, "data": e.data} for e in batch)
        after = batch[-1].seq


def _chrome_pids(mark: str) -> set[int]:
    """Live `chrome-headless-shell` processes that carry `MARK=mark`."""
    needle = f"{MARK}={mark}".encode() + b"\0"
    found: set[int] = set()
    proc = Path("/proc")
    if not proc.is_dir():
        return found
    for entry in proc.iterdir():
        if not entry.name.isdigit():
            continue
        try:
            if b"chrome-headless-shell" not in (entry / "cmdline").read_bytes():
                continue
            if needle in (entry / "environ").read_bytes():
                found.add(int(entry.name))
        except OSError:
            continue
    return found


def reap_chromium(mark: str) -> int:
    """SIGKILL the run's leftover Chromium processes; how many."""
    pids = _chrome_pids(mark)
    for pid in pids:
        with contextlib.suppress(OSError):
            os.kill(pid, signal.SIGKILL)
    return len(pids)


def _loop_provider_failure(
    arm: Arm, run: dict[str, Any], calls: list[dict[str, Any]], builder: str = "native"
) -> None:
    """Section 4: a provider failure is a harness error, not a failed build. The builder
    ends a loop run `failed` when a model call fails after step 1 (step 1 is retried in
    `_loop_build`); that run's last builder call did not come back `ok`. An outside
    builder's `failed` is its non-zero exit: the engine cannot tell a provider failure
    from a failed build there, so it counts as a failed build (ADR-017 section 5.2)."""
    if arm != "loop" or run.get("end") != "failed" or builder != "native":
        return
    rows = [c for c in calls if str(c.get("role") or "").startswith("builder:")]
    if rows and rows[-1].get("outcome") != "ok":
        raise HarnessError(run["run_id"], f"provider:{rows[-1].get('outcome')}")


def _one_run(
    dsettings: Settings,
    folder: Path,
    facts: dict[str, Any],
    case: Case,
    arm: Arm,
    repeat: int,
    ov: Overrides,
) -> dict[str, Any]:
    """Run one case in one arm, measure it, and return its line (never raises)."""
    identity = {
        "set_id": facts["set_id"], "kind": facts["kind"], "case": case.id, "size": case.size,
        "expect": case.expect, "arm": arm, "repeat": repeat,
    }  # fmt: skip
    line: dict[str, Any] = dict.fromkeys(eval_metrics.RUN_KEYS)
    builder = builder_of(facts)
    target = target_of(facts)
    phone = target == flutter_target.TARGET
    try:
        run = (run_engine_arm if arm == "engine" else run_loop_arm)(
            dsettings, case, overrides=ov, builder=builder, target=target
        )
        line["run_id"] = run["run_id"]
        end_items = end_measure(
            Path(run["workspace"]),
            list(case.criteria),
            _kit(ov) if phone else _checker(ov),
            dsettings.artifacts_dir / run["run_id"] / "end",
            target=target,
            protected=run.get("protected"),
            settings=dsettings,
        )
        record = open_record(dsettings.record_path)
        try:
            calls = record.model_calls(run["run_id"])
            _loop_provider_failure(arm, run, calls, builder)
            measured = eval_metrics.measure(
                arm=arm,
                criteria=list(case.criteria),
                rows=record.build_steps(run["run_id"]),
                calls=calls,
                events=_events(record, run["run_id"]),
                end_items=end_items,
                end=run["end"],
                seconds=run["seconds"],
                target=target,
            )
        finally:
            record.close()
        if phone:
            measured["tests_restored"] = int(run.get("tests_restored") or 0)
            measured["tests_changed"] = run.get("tests_changed") if arm == "loop" else None
        line["end"] = run["end"]
        line["end_items"] = end_items
        line["seconds"] = run["seconds"]
        line.update({k: v for k, v in measured.items() if k in line})
        line["run_id"] = run["run_id"]
    except HarnessError as exc:
        line["run_id"] = line["run_id"] or exc.run_id
        line["error"] = exc.error
        line["error_kind"] = "harness"
    except Exception as exc:
        line["error"] = _error_name(exc)
        line["error_kind"] = "harness"
    finally:
        mark = os.environ.get(MARK)
        if mark:
            reap_chromium(mark)
    line.update(identity)  # the metrics never overwrite who the run was
    return line


def summarize_set(folder: Path, facts: dict[str, Any], stopped: str | None) -> dict[str, Any]:
    """Write `summary.json` and `write-up.md` from the set's facts and `runs.jsonl`."""
    lines = read_lines(folder)
    parts = eval_metrics.summarize(lines, repeats=int(facts["repeats"]))
    whole = {
        **{k: facts.get(k) for k in SET_FACTS},
        "finished_at": to_iso(utc_now()),
        "stopped": stopped,
        **{k: parts.get(k) for k in ("aggregates", "cases", "noise", "guard")},
    }
    summary = {k: whole.get(k) for k in eval_metrics.SUMMARY_KEYS}
    summary["rulebook"] = facts.get("rulebook") or "demo"
    summary["change"] = facts.get("change") or "-"
    if builder_of(facts) != "native":
        # ADR-017 section 11; a native summary keeps its keys (read as `native`)
        summary["builder"] = builder_of(facts)
        summary["builder_version"] = facts.get("builder_version")
        summary["caps"] = facts.get("caps")
    if target_of(facts) != PHONE_WEB:
        # ADR-019 section 17.2; a web summary keeps its keys (read as `web-small`)
        summary["target"] = target_of(facts)
        summary["flutter"] = eval_metrics.flutter_summary(lines, repeats=int(facts["repeats"]))
    _write_json(folder / SUMMARY_FILE, summary)
    (folder / WRITE_UP_FILE).write_text(eval_metrics.write_up(summary, lines), encoding="utf-8")
    return summary


def builder_of(facts: dict[str, Any]) -> str:
    """A set's builder: `native` for a set recorded before ADR-017."""
    return str(facts.get("builder") or "native")


def target_of(facts: dict[str, Any]) -> str:
    """A set's build target: `web-small` for a set recorded before ADR-019."""
    return str(facts.get("target") or PHONE_WEB)


PHONE_NEEDS_OUTSIDE = (
    "a phone app is built by an outside builder: give --builder opencode or claude-code"
)


def check_target(settings: Settings, target: str, builder: str, ov: Overrides) -> None:
    """A phone file (ADR-019 section 17.2) refuses the built-in builder and a Flutter kit
    that is not ready (`flutter: <first missing item>`, as the tests stage says it)."""
    if target != flutter_target.TARGET:
        return
    if builder not in outside_builder.OUTSIDE:
        raise SetRefusedError(PHONE_NEEDS_OUTSIDE)
    missing = [str(m) for m in _kit(ov).ready(settings)]
    if missing:
        raise SetRefusedError(f"flutter: {missing[0]}")


def builder_version(settings: Settings, name: str) -> str | None:
    """The builder's version for `set.json`: None for `native` (the engine commit says
    it); the first line of the program's `--version` for an outside builder, run by the
    adapter's own reader (allow-listed environment, own process group, a deadline).
    Refuses the set when the program is not available."""
    if name == "native":
        return None
    if name not in outside_builder.OUTSIDE:
        raise SetRefusedError("unknown builder: give native, opencode or claude-code")
    program = outside_builder.find(name, settings)
    if program is None:
        setting = "FACTORY_OPENCODE_BIN" if name == "opencode" else "FACTORY_CLAUDE_CODE_BIN"
        raise SetRefusedError(f"the builder {name} is not available (check {setting})")
    here = settings.data_dir
    here.mkdir(parents=True, exist_ok=True)
    return outside_builder._version(program, name, here)  # pyright: ignore[reportPrivateUsage]


def _start_facts(
    settings: Settings,
    options: SetOptions,
    cases_hash: str,
    version: int,
    builder: str,
    builder_ver: str | None,
    target: str = PHONE_WEB,
) -> dict[str, Any]:
    commit, clean = engine_commit()
    models, server = _server_facts(settings)
    kind = options.kind
    return {
        "set_id": _new_set_id(settings, kind, cases_hash),
        "kind": kind,
        "started_at": to_iso(utc_now()),
        "engine_commit": commit,
        "tree_clean": clean,
        "cases_hash": cases_hash,
        "cases_version": version,
        "cases_file": _cases_file(options.cases_path),
        "prompt_hash": prompt_hash(),
        "models": models,
        "server": server,
        "arms": list(options.arms),
        "repeats": 1 if kind == "smoke" else options.repeats,
        "only_cases": list(options.only_cases),
        # the demo rulebook as shipped with the engine at this commit, seeded fresh
        "rulebook": f"demo @ {(commit or 'unknown')[:8]}",
        "change": options.change or "-",
        "builder": builder,
        "builder_version": builder_ver,
        "caps": set_caps(settings, builder, target).to_dict(),
        "target": target,
    }


def run_set(settings: Settings, options: SetOptions, *, overrides: Overrides | None = None) -> Path:
    """Run a set and return its folder. Writes `runs.jsonl` as it goes, then
    `summary.json` and `docs`-ready write-up text (`write-up.md` in the folder; the CLI
    copies it to `docs/evals/C-<set-id>.md`)."""
    ov = overrides or Overrides()
    clock = _clock(ov)
    began = clock()
    if options.kind == "recovery":
        raise SetRefusedError("a recovery set runs through eval_recovery.run_recovery")
    check_server(settings, options.spend_stop)
    cases, cases_hash, version = eval_cases.load(options.cases_path)
    target = eval_cases.file_target(cases)
    if options.continue_id is not None:
        folder = set_dir(settings, options.continue_id)
        if not (folder / SET_FILE).is_file():
            raise SetRefusedError("no such set to continue")
        facts = json.loads((folder / SET_FILE).read_text(encoding="utf-8"))
        if facts.get("cases_hash") != cases_hash:
            raise SetRefusedError("the case file changed since the set started")
        builder = builder_of(facts)
        if options.builder is not None and options.builder != builder:
            raise SetRefusedError(f"the set was started with the builder {builder}")
        check_target(settings, target, builder, ov)
        # the set runs on the server file copied at its start: resolve the models there
        models = _server_facts(data_settings(settings, folder / "data", builder, target))[0]
        if models != facts.get("models"):
            raise SetRefusedError("the resolved models changed since the set started")
        check_builder_model(models, options.builder_model)
        if builder_version(settings, builder) != facts.get("builder_version"):
            raise SetRefusedError("the builder's version changed since the set started")
    else:
        builder = options.builder or "native"
        check_target(settings, target, builder, ov)
        models = _server_facts(settings)[0]
        check_builder_model(models, options.builder_model)
        builder_ver = builder_version(settings, builder)
        if options.kind == "full" and not _smoke_passed(settings, cases_hash, models, builder):
            raise SetRefusedError(
                "run a smoke set on these cases, models and builder first, with no harness error"
            )
        facts = _start_facts(settings, options, cases_hash, version, builder, builder_ver, target)
        folder = set_dir(settings, facts["set_id"])
        folder.mkdir(parents=True)
        _write_json(folder / SET_FILE, facts)
    kind: Kind = facts["kind"]
    chosen = choose_cases(cases, kind, tuple(facts.get("only_cases") or ()), target)
    arms: tuple[Arm, ...] = tuple(facts["arms"])
    dsettings = data_settings(settings, folder / "data", builder, target)
    if isinstance(facts.get("caps"), dict):  # a continued set keeps the caps it started with
        dsettings = dataclasses.replace(dsettings, caps=Caps.from_dict(facts["caps"]))
    # a continued set runs on the server file copied at its start: check that one too
    check_server(dsettings, options.spend_stop)
    done = {(ln.get("case"), ln.get("arm"), ln.get("repeat")) for ln in read_lines(folder)}
    old_mark = os.environ.get(MARK)
    os.environ[MARK] = f"eval-c-{os.getpid()}-{secrets.token_hex(4)}"
    stopped: str | None = None
    in_a_row = 0
    try:
        for case, arm, repeat in run_order(chosen, arms, int(facts["repeats"])):
            if (case.id, arm, repeat) in done:
                continue
            if clock() - began >= options.hours * 3600:
                stopped = "wall-clock"
                break
            if options.spend_stop is not None and _spent(dsettings) >= options.spend_stop:
                stopped = "spend-stop"
                break
            line = _one_run(dsettings, folder, facts, case, arm, repeat, ov)
            _append_line(folder, line)
            in_a_row = in_a_row + 1 if line["error_kind"] == "harness" else 0
            if in_a_row >= HARNESS_ERRORS_IN_A_ROW:
                stopped = "harness-errors"
                break
    finally:
        if old_mark is None:
            os.environ.pop(MARK, None)
        else:
            os.environ[MARK] = old_mark
    summarize_set(folder, facts, stopped)
    return folder


def report(settings: Settings, set_id: str) -> dict[str, Any]:
    """Rewrite a set's `summary.json` and `write-up.md` from its `runs.jsonl` (keeping its
    stop reason) and return the summary."""
    folder = set_dir(settings, set_id)
    if not (folder / SET_FILE).is_file():
        raise SetRefusedError("no such set")
    facts = json.loads((folder / SET_FILE).read_text(encoding="utf-8"))
    old = folder / SUMMARY_FILE
    stopped = json.loads(old.read_text(encoding="utf-8")).get("stopped") if old.is_file() else None
    return summarize_set(folder, facts, stopped)


def regression_rows(settings: Settings, set_id: str, previous_id: str | None) -> str:
    """The set's rows for `docs/evals/regression.md`, against a previous set's summary."""
    summary = json.loads((set_dir(settings, set_id) / SUMMARY_FILE).read_text(encoding="utf-8"))
    previous = None
    if previous_id is not None:
        path = set_dir(settings, previous_id) / SUMMARY_FILE
        if not path.is_file():
            raise SetRefusedError("no summary for the previous set")
        previous = json.loads(path.read_text(encoding="utf-8"))
    return eval_metrics.regression_row(summary, previous)
