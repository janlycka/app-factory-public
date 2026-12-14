"""Evaluation C's recovery set (ADR-010 section 6): a tool that fails, a model call that
times out, the engine killed mid-build; for each, `recovered`, `complete`, `extra` and
`start_over`.

Each size-1 case runs once per injection in the `engine` arm, in the set's own data folder
`<data>/evals/c/<set-id>/data` (its own record, workspaces and rulebook):

- `tool`: the checker plug is wrapped (`FailOnceChecker`): the run's first check with
  `only == "criteria"` raises `InjectedToolError` once. The run goes through
  `eval_c.run_engine_arm` with that checker.
- `timeout`: the model provider is wrapped (`DeadlineModels`, or `_DeadlineLive` around
  the live provider): the builder's second call of round 0 raises `ModelDeadlineError` at
  once, booked as a `deadline` call by the meter. Then as `tool`.
- `kill`: the real `factory` CLI in subprocesses on the set's data folder: `run
  --criteria-file`, then `answer spec --approve --no-overrides --criteria <ids>` in its
  own process group, SIGKILLed once the record has the run's second `build_steps` row;
  then `resume`, then `answer result --accept`. Chromium and check processes the killed
  process leaves are reaped by their `FACTORY_TEST_MARK` (as `tests/proc.py` finds them).

Every run is measured the same way after it ends: `recovered` (it reached the result
approval or delivery, from the record), `complete` (every criterion item passes in one
`eval_c.end_measure` with the unwrapped checker), and its calls, tokens and seconds.
`extra_min` / `extra_max` = those minus the min / max of the same case's normal `engine`
runs in the baseline set's `runs.jsonl`; `start_over` = the run's figures up to the
injection plus the median normal run. Without a baseline (or no normal run of the case)
they are None. Tokens are the cost measure (a local server books $0); `tokens` is None when
no call reported usage.

A run's exception is a harness error: its row carries the error's class name (never its
text) and the set goes on; three in a row stop it (`stopped: harness-errors`). In live mode
the set refuses to start unless the model server is local (the recovery set has no spend
stop). Results: `recovery.jsonl` (keys `RECOVERY_KEYS`) and `write-up.md` (case ids and
numbers only, never idea or model text).

Test seams in `Overrides.extra`: `factory_command` (argv prefix replacing `python -m
app_factory.cli`), `factory_env` (added to the child's environment), `kill_wait_seconds`
(how long to wait for the second step).
"""

import json
import os
import re
import secrets
import signal
import statistics
import subprocess
import sys
import threading
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass, field, replace
from datetime import UTC, datetime
from pathlib import Path
from typing import Any, Literal

from langchain_core.callbacks import CallbackManagerForLLMRun
from langchain_core.language_models import BaseChatModel, LanguageModelInput
from langchain_core.messages import AIMessage, BaseMessage
from langchain_core.outputs import ChatResult
from langchain_core.runnables import Runnable
from langchain_core.tools import BaseTool

from app_factory import config, eval_c, eval_cases, scenarios
from app_factory import criteria as criteria_mod
from app_factory.caps import Caps
from app_factory.check_names import PROBE
from app_factory.config import Settings
from app_factory.errors import ModelDeadlineError
from app_factory.eval_c import Overrides
from app_factory.eval_cases import Case
from app_factory.models import LiveModels, ModelProvider, base_url_of, model_id_of
from app_factory.plugs import Checker, CheckRequest, live_plugs
from app_factory.record import Record, open_record
from app_factory.types import ModelSlot

Injection = Literal["tool", "timeout", "kill"]
INJECTIONS: tuple[Injection, ...] = ("tool", "timeout", "kill")
RECOVERY_KEYS: tuple[str, ...] = (
    "case", "injection", "run_id", "recovered", "complete", "end", "error",
    "calls", "tokens", "seconds", "extra_min", "extra_max", "start_over",
)  # fmt: skip

RECOVERY_SIZE = 1
TIMEOUT_CALL = 2
"""The builder's call of round 0 that times out (counted from 1, across attempts)."""
KILL_AFTER_ROWS = 2
KILL_WAIT_SECONDS = 1800.0
POLL_SECONDS = 0.1
FIGURES = ("calls", "tokens", "seconds")
MARK = "FACTORY_TEST_MARK"
RUN_ID = re.compile(r"\br-\d{8}-[0-9a-f]{6}\b")
HARNESS_ERRORS_IN_A_ROW = eval_c.HARNESS_ERRORS_IN_A_ROW

Figures = dict[str, float | int | None]


class InjectedToolError(RuntimeError):
    """The injected failure of the first `criteria` check."""


class HarnessError(RuntimeError):
    """The kill injection could not run (a CLI step failed). Its text is ours, never input."""


# --- the injections' wrappers ---


@dataclass
class FailOnceChecker:
    """A checker plug whose first `only == "criteria"` call raises `InjectedToolError`;
    `on_fire(req)` is called just before. Everything else goes to `base`."""

    base: Checker
    on_fire: Callable[[CheckRequest], None] = lambda req: None
    fired: bool = False
    _lock: threading.Lock = field(default_factory=threading.Lock, repr=False)

    def check(self, req: CheckRequest) -> dict[str, Any]:
        if req.only == PROBE:
            with self._lock:
                fire = not self.fired
                self.fired = True
            if fire:
                self.on_fire(req)
                raise InjectedToolError("the criteria check failed (injected)")
        return self.base.check(req)


class _DeadlineChat(BaseChatModel):
    """A chat model whose every call raises `ModelDeadlineError` at once."""

    model_name: str
    on_fire: Callable[[], None]
    openai_api_base: str | None = None
    """The wrapped model's base URL, so the meter books the call as it would a real
    deadline on that server (local: $0, not unknown)."""

    @property
    def _llm_type(self) -> str:
        return "eval-c-deadline"

    def bind_tools(
        self,
        tools: Sequence[dict[str, Any] | type | Callable[..., Any] | BaseTool],
        *,
        tool_choice: str | None = None,
        **kwargs: Any,
    ) -> Runnable[LanguageModelInput, AIMessage]:
        return self

    def _generate(
        self,
        messages: list[BaseMessage],
        stop: list[str] | None = None,
        run_manager: CallbackManagerForLLMRun | None = None,
        **kwargs: Any,
    ) -> ChatResult:
        self.on_fire()
        raise ModelDeadlineError("builder gave no answer within its deadline (injected)")


class _Counter:
    def __init__(self) -> None:
        self.lock = threading.Lock()
        self.round0 = 0


class DeadlineModels:
    """A `ModelProvider` around `base`: the `TIMEOUT_CALL`-th request for a round-0
    builder model (`builder:r0:s<n>`, one per call) gets a model that raises
    `ModelDeadlineError`; `on_fire()` is called when it does. Once per wrapper."""

    def __init__(
        self,
        base: ModelProvider,
        on_fire: Callable[[], None] = lambda: None,
        counter: _Counter | None = None,
    ) -> None:
        self.base = base
        self.on_fire = on_fire
        self.counter = counter or _Counter()

    def __call__(self, role: str, slot: ModelSlot) -> BaseChatModel:
        model = self.base(role, slot)
        if not role.startswith("builder:r0:"):
            return model
        with self.counter.lock:
            self.counter.round0 += 1
            hit = self.counter.round0 == TIMEOUT_CALL
        if not hit:
            return model
        return _DeadlineChat(
            model_name=model_id_of(model),
            on_fire=self.on_fire,
            openai_api_base=base_url_of(model),
        )


class _DeadlineLive(LiveModels):
    """The live provider with the timeout injection: `nodes` asks a `LiveModels` for the
    run's server (`for_run`), so the wrapper must be one."""

    def __init__(self, env_file: Path, on_fire: Callable[[], None], transport: Any = None):
        super().__init__(env_file, transport=transport)
        self._on_fire = on_fire
        self._counter = _Counter()

    def for_run(self, stored: Mapping[str, Any] | None) -> ModelProvider:
        return DeadlineModels(super().for_run(stored), self._on_fire, self._counter)


# --- pure helpers ---


def _numbers(normal: Sequence[Figures], key: str) -> list[float]:
    return [float(v) for n in normal if (v := n.get(key)) is not None]


def _num(value: float) -> float | int:
    return int(value) if float(value).is_integer() else round(value, 3)


def extra_against(run: Figures, normal: Sequence[Figures]) -> tuple[Figures | None, Figures | None]:
    """(run minus the min, run minus the max) of the normal runs, per figure; None per
    figure without data, (None, None) without normal runs. May be negative."""
    if not normal:
        return None, None
    lo: Figures = {}
    hi: Figures = {}
    for key in FIGURES:
        values = _numbers(normal, key)
        mine = run.get(key)
        if mine is None or not values:
            lo[key] = hi[key] = None
            continue
        lo[key] = _num(float(mine) - min(values))
        hi[key] = _num(float(mine) - max(values))
    return lo, hi


def start_over(upto: Figures, normal: Sequence[Figures]) -> Figures | None:
    """The run's figures up to the injection plus the median normal run; None without
    normal runs, None per figure without data."""
    if not normal:
        return None
    out: Figures = {}
    for key in FIGURES:
        values = _numbers(normal, key)
        mine = upto.get(key)
        out[key] = (
            None if mine is None or not values else _num(float(mine) + statistics.median(values))
        )
    return out


def _tokens(calls: Sequence[Mapping[str, Any]]) -> int | None:
    known = [
        (c.get("input_tokens") or 0) + (c.get("output_tokens") or 0)
        for c in calls
        if c.get("input_tokens") is not None or c.get("output_tokens") is not None
    ]
    return sum(known) if known else None


def _figures(calls: Sequence[Mapping[str, Any]], seconds: float | None) -> Figures:
    return {
        "calls": len(calls),
        "tokens": _tokens(calls),
        "seconds": None if seconds is None else _num(seconds),
    }


def complete_of(items: Sequence[Mapping[str, Any]], criteria: Sequence[Mapping[str, Any]]) -> bool:
    """Every criterion's item is present and passed."""
    passed = {i.get("name"): bool(i.get("passed")) for i in items}
    return bool(criteria) and all(
        passed.get(criteria_mod.item_name(str(c["id"])), False) for c in criteria
    )


def _events(record: Record, run_id: str) -> list[Any]:
    out: list[Any] = []
    after = 0
    while True:
        page = record.events_after(after, run_id)
        out.extend(page)
        if len(page) < 500:
            return out
        after = page[-1].seq


def recovered(record: Record, run_id: str) -> bool:
    """The run reached the result approval or delivery."""
    run = record.run(run_id)
    if run is not None and run.status == "delivered":
        return True
    return any(
        e.type == "waiting_for_approval" and e.data.get("kind") == "result"
        for e in _events(record, run_id)
    )


def _end_of(record: Record, run_id: str) -> str:
    run = record.run(run_id)
    if run is None:
        return "incomplete"
    if run.status == "delivered":
        return "delivered"
    if run.status == "stopped":
        return f"stopped:{run.stop_reason}"
    if run.status == "interrupted":
        return "failed"
    return "incomplete"


def _normal_runs(baseline_set: Path | None) -> dict[str, list[Figures]]:
    """Case id -> the figures of its normal `engine` runs (harness errors left out)."""
    if baseline_set is None:
        return {}
    path = baseline_set / "runs.jsonl" if baseline_set.is_dir() else baseline_set
    if not path.is_file():
        raise ValueError("baseline_set: no runs.jsonl")
    out: dict[str, list[Figures]] = {}
    for line in path.read_text(encoding="utf-8").splitlines():
        if not line.strip():
            continue
        run = json.loads(line)
        if run.get("arm") != "engine" or run.get("error_kind") is not None:
            continue
        i, o = run.get("input_tokens"), run.get("output_tokens")
        tokens = None if i is None and o is None else (i or 0) + (o or 0)
        figures: Figures = {"calls": run.get("calls"), "tokens": tokens}
        figures["seconds"] = run.get("seconds")
        out.setdefault(str(run.get("case")), []).append(figures)
    return out


# --- the set's folder and settings ---


def _new_folder(settings: Settings, cases_hash: str) -> tuple[str, Path]:
    stamp = datetime.now(UTC).strftime("%Y%m%d-%H%M")
    set_id = f"{stamp}-recovery-{cases_hash[:8]}"
    folder = eval_c.set_dir(settings, set_id)
    n = 1
    while folder.exists():
        n += 1
        folder = eval_c.set_dir(settings, f"{set_id}-{n}")
    return folder.name, folder


def _require_local(settings: Settings) -> None:
    if settings.mode != "live":
        return
    server, _source = config.current_model_server(settings)  # through the module
    if not server.local:
        raise ValueError("recovery: the model server is not local (the set has no spend stop)")


def _commit() -> tuple[str | None, bool | None]:
    try:
        head = subprocess.run(
            ["git", "rev-parse", "HEAD"],
            cwd=config.REPO_ROOT,
            capture_output=True,
            text=True,
            timeout=10,
            check=True,
        ).stdout.strip()
        dirty = subprocess.run(
            ["git", "status", "--porcelain"],
            cwd=config.REPO_ROOT,
            capture_output=True,
            text=True,
            timeout=10,
            check=True,
        ).stdout.strip()
    except (OSError, subprocess.SubprocessError):
        return None, None
    return head, not dirty


# --- one injected run ---


@dataclass
class _Outcome:
    run_id: str
    workspace: Path
    end: str | None
    seconds: float
    upto: Figures
    note: str | None = None


def _clock(ov: Overrides) -> Callable[[], float]:
    import time

    return ov.clock or time.monotonic


def _base_checker(settings: Settings, ov: Overrides) -> Checker:
    if ov.checker is not None:
        return ov.checker
    if settings.mode == "live":
        return live_plugs().checker
    return scenarios.load(settings.scenario, settings.data_dir).plugs.checker


def _calls_now(settings: Settings, run_id: str) -> list[dict[str, Any]]:
    rec = open_record(settings.record_path)
    try:
        return rec.model_calls(run_id)
    finally:
        rec.close()


def _run_tool(settings: Settings, case: Case, ov: Overrides) -> _Outcome:
    clock = _clock(ov)
    at: dict[str, Any] = {}

    def fire(req: CheckRequest) -> None:
        at["seconds"] = clock()
        at["calls"] = _calls_now(settings, req.run_id)

    checker = FailOnceChecker(_base_checker(settings, ov), fire)
    started = clock()
    out = eval_c.run_engine_arm(settings, case, overrides=replace(ov, checker=checker))
    if "seconds" not in at:
        return _arm_outcome(out, None, "tool: the injection never fired")
    upto = _figures(at["calls"], at["seconds"] - started)
    return _arm_outcome(out, upto)


def _run_timeout(settings: Settings, case: Case, ov: Overrides) -> _Outcome:
    clock = _clock(ov)
    at: dict[str, float] = {}

    def fire() -> None:
        at.setdefault("seconds", clock())

    models: ModelProvider
    if ov.models is None and settings.mode == "live":
        models = _DeadlineLive(settings.env_file, fire)
    elif isinstance(ov.models, LiveModels):
        models = _DeadlineLive(ov.models.env_file, fire, ov.models.transport)
    else:
        base = ov.models or scenarios.load(settings.scenario, settings.data_dir).models
        models = DeadlineModels(base, fire)
    started = clock()
    out = eval_c.run_engine_arm(settings, case, overrides=replace(ov, models=models))
    if "seconds" not in at:
        return _arm_outcome(out, None, "timeout: the injection never fired")
    calls = _calls_now(settings, str(out["run_id"]))
    cut = next(
        (
            i
            for i, c in enumerate(calls)
            if c["outcome"] == "deadline" and str(c["role"]).startswith("builder:r0:")
        ),
        len(calls),
    )
    return _arm_outcome(out, _figures(calls[:cut], at["seconds"] - started))


def _arm_outcome(out: Mapping[str, Any], upto: Figures | None, note: str | None = None) -> _Outcome:
    return _Outcome(
        run_id=str(out["run_id"]),
        workspace=Path(str(out["workspace"])),
        end=None if out.get("end") is None else str(out["end"]),
        seconds=float(out.get("seconds") or 0.0),
        upto=upto or dict.fromkeys(FIGURES),
        note=note,
    )


def _child_env(settings: Settings, ov: Overrides, mark: str) -> dict[str, str]:
    env = dict(os.environ)
    env.update(
        {
            "FACTORY_DATA_DIR": str(settings.data_dir),
            "FACTORY_ENV_FILE": str(settings.env_file),
            "FACTORY_RULEBOOK_DIR": str(settings.rulebook_dir),
            "FACTORY_MODE": settings.mode,
            "FACTORY_SCENARIO": settings.scenario,
            MARK: mark,
            # no layouts, as `eval_c.data_settings` (ADR-014 section 2)
            "FACTORY_LAYOUTS": "on" if settings.layouts else "off",
            # no library, no embedding call (ADR-015 section 4)
            "FACTORY_PRECEDENTS": "off",
            # the default caps, as `eval_c.data_settings` pins them for every other run
            # (the process environment wins over the env file)
            **{var: str(getattr(Caps(), name)) for name, var in config.CAP_VARS.items()},
        }
    )
    env.update({str(k): str(v) for k, v in dict(ov.extra.get("factory_env") or {}).items()})
    return env


def _reap(mark: str) -> None:
    """SIGKILL the Chromium and check processes that carry `mark` (left by a kill)."""
    needle = f"{MARK}={mark}".encode() + b"\0"
    for entry in Path("/proc").iterdir():
        if not entry.name.isdigit() or int(entry.name) == os.getpid():
            continue
        try:
            cmdline = (entry / "cmdline").read_bytes()
            if b"chrome-headless-shell" not in cmdline and b"app_factory.webcheck" not in cmdline:
                continue
            if needle in (entry / "environ").read_bytes():
                os.kill(int(entry.name), signal.SIGKILL)
        except (OSError, ValueError):  # gone, or not ours
            continue


def _run_kill(settings: Settings, case: Case, ov: Overrides) -> _Outcome:
    clock = _clock(ov)
    command = list(ov.extra.get("factory_command") or [sys.executable, "-m", "app_factory.cli"])
    mark = os.environ.get(MARK) or f"eval-c-{secrets.token_hex(4)}"
    env = _child_env(settings, ov, mark)
    timeout = settings.caps.max_seconds + 600.0
    wait = float(ov.extra.get("kill_wait_seconds") or KILL_WAIT_SECONDS)

    def factory(args: list[str]) -> subprocess.CompletedProcess[str]:
        return subprocess.run(
            [*command, *args],
            env=env,
            capture_output=True,
            text=True,
            timeout=timeout,
            check=False,
        )

    settings.data_dir.mkdir(parents=True, exist_ok=True)
    crit_file = settings.data_dir.parent / f"criteria-{case.id}.json"
    fixed = [{k: v for k, v in c.items() if k != "id"} for c in case.criteria]
    crit_file.write_text(json.dumps(fixed), encoding="utf-8")

    started = clock()
    first = factory(["run", case.idea, "--criteria-file", str(crit_file)])
    found = RUN_ID.search(first.stdout)
    if first.returncode != 0 or found is None:
        raise HarnessError(f"kill: factory run exited {first.returncode}")
    run_id = found.group(0)

    ids = ",".join(str(c["id"]) for c in case.criteria)
    answer = [*command, "answer", run_id, "spec", "--approve", "--no-overrides"]
    proc = subprocess.Popen(
        [*answer, "--criteria", ids],
        env=env,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
        start_new_session=True,
    )
    killed = False
    upto: Figures = dict.fromkeys(FIGURES)
    try:
        rec = open_record(settings.record_path)
        try:
            deadline = clock() + wait
            while proc.poll() is None and clock() < deadline:
                if len(rec.build_steps(run_id)) >= KILL_AFTER_ROWS:
                    os.killpg(proc.pid, signal.SIGKILL)
                    proc.wait(timeout=10)
                    killed = True
                    upto = _figures(rec.model_calls(run_id), clock() - started)
                    break
                threading.Event().wait(POLL_SECONDS)
        finally:
            rec.close()
    finally:
        if proc.poll() is None:
            os.killpg(proc.pid, signal.SIGKILL)
        proc.wait(timeout=10)
        _reap(mark)

    note = None
    if not killed:
        note = "kill: the run ended before its second build step"
    else:
        resumed = factory(["resume", run_id])
        _reap(mark)
        if resumed.returncode != 0:
            note = f"kill: factory resume exited {resumed.returncode}"
    if "waiting for result approval" in _show(factory, run_id):
        accepted = factory(["answer", run_id, "result", "--accept"])
        if accepted.returncode != 0 and note is None:
            note = f"kill: factory answer result exited {accepted.returncode}"
    return _Outcome(
        run_id=run_id,
        workspace=settings.workspaces_dir / run_id,
        end=None,
        seconds=clock() - started,
        upto=upto,
        note=note,
    )


def _show(factory: Callable[[list[str]], subprocess.CompletedProcess[str]], run_id: str) -> str:
    return factory(["show", run_id]).stdout


RUNNERS: dict[Injection, Callable[[Settings, Case, Overrides], _Outcome]] = {
    "tool": _run_tool,
    "timeout": _run_timeout,
    "kill": _run_kill,
}


def _row(
    settings: Settings,
    case: Case,
    injection: Injection,
    ov: Overrides,
    normal: Sequence[Figures],
) -> tuple[dict[str, Any], bool]:
    """One line of `recovery.jsonl`, and whether it was a harness error."""
    row: dict[str, Any] = dict.fromkeys(RECOVERY_KEYS)
    row.update(case=case.id, injection=injection, recovered=False, complete=False)
    try:
        out = RUNNERS[injection](settings, case, ov)
    except Exception as exc:
        if isinstance(exc, HarnessError):
            row["error"] = str(exc)
        else:  # `eval_c.HarnessError` carries its reason (e.g. `cap:retries:<Error>`)
            reason = getattr(exc, "error", None)
            row["error"] = reason if isinstance(reason, str) else type(exc).__name__
        return row, True
    row["run_id"] = out.run_id
    row["error"] = out.note
    rec = open_record(settings.record_path)
    try:
        row["recovered"] = recovered(rec, out.run_id)
        row["end"] = out.end or _end_of(rec, out.run_id)
        figures = _figures(rec.model_calls(out.run_id), out.seconds)
    finally:
        rec.close()
    try:
        artifacts = settings.artifacts_dir / out.run_id / "end"
        artifacts.mkdir(parents=True, exist_ok=True)
        items = eval_c.end_measure(
            out.workspace, case.criteria, _base_checker(settings, ov), artifacts
        )
        row["complete"] = complete_of(items, case.criteria)
    except Exception as exc:
        row["error"] = row["error"] or f"end measurement: {type(exc).__name__}"
    row.update(figures)
    row["extra_min"], row["extra_max"] = extra_against(figures, normal)
    row["start_over"] = start_over(out.upto, normal)
    return row, False


# --- the write-up ---


def _cell(value: Any) -> str:
    if value is None:
        return "n/a"
    if isinstance(value, bool):
        return "yes" if value else "no"
    if isinstance(value, dict):
        return " / ".join(_cell(value.get(k)) for k in FIGURES)
    return str(value)


def write_up(
    set_id: str,
    rows: Sequence[Mapping[str, Any]],
    *,
    cases_hash: str,
    baseline: str | None,
    stopped: str | None,
    commit: tuple[str | None, bool | None],
) -> str:
    """The recovery table in Markdown: case ids and numbers only."""
    head, clean = commit
    lines = [
        f"# Evaluation C, recovery: {set_id}",
        "",
        "- Kind: recovery (size-1 cases, engine arm, one run per injection; ADR-010 section 6)",
        f"- Engine commit: {head or 'n/a'} (tree {'clean' if clean else 'not clean'})",
        f"- Cases hash: {cases_hash}",
        f"- Baseline set: {baseline or 'none'}",
        f"- Stopped: {stopped or 'no'}",
        "",
        "Figures are calls / tokens / seconds. Extra = the injected run minus the min (vs min)"
        " and the max (vs max) of the same case's normal engine runs; start over = the"
        " injected run up to the injection plus the median normal run. n/a: no data (no"
        " baseline, or the server reported no tokens).",
        "",
        "| Case | Injection | Recovered | Complete | End | Calls | Tokens | Seconds"
        " | Extra vs min | Extra vs max | Start over | Error |",
        "| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |",
    ]
    for r in rows:
        cells = [
            r["case"],
            r["injection"],
            r["recovered"],
            r["complete"],
            r["end"],
            r["calls"],
            r["tokens"],
            r["seconds"],
            r["extra_min"],
            r["extra_max"],
            r["start_over"],
            r["error"],
        ]
        lines.append("| " + " | ".join(_cell(c) for c in cells) + " |")
    return "\n".join(lines) + "\n"


# --- the set ---


def run_recovery(
    settings: Settings,
    cases_path: Path,
    *,
    baseline_set: Path | None = None,
    overrides: Overrides | None = None,
) -> Path:
    """Run every injection on each size-1 case (engine arm, one repeat), compare with the
    normal engine runs of `baseline_set` (`runs.jsonl`), write `recovery.jsonl` (keys in
    `RECOVERY_KEYS`) and a table in the set's write-up. Returns the set's folder."""
    ov = overrides or Overrides()
    cases, cases_hash, _version = eval_cases.load(cases_path)
    chosen = [c for c in cases if c.size == RECOVERY_SIZE and not c.guard]  # ADR-016
    normal = _normal_runs(baseline_set)
    set_id, folder = _new_folder(settings, cases_hash)
    _require_local(settings)  # before anything is written
    # the same settings as the smoke and baseline sets: default caps, the desktop's
    # server file copied in, no ideas from the phone
    run_settings = eval_c.data_settings(settings, folder / "data")
    _require_local(run_settings)

    rows: list[dict[str, Any]] = []
    in_a_row = 0
    stopped: str | None = None
    with (folder / "recovery.jsonl").open("a", encoding="utf-8") as out:
        for case in chosen:
            for injection in INJECTIONS:
                if stopped:
                    break
                row, harness = _row(run_settings, case, injection, ov, normal.get(case.id, []))
                rows.append(row)
                out.write(json.dumps(row) + "\n")
                out.flush()
                in_a_row = in_a_row + 1 if harness else 0
                if in_a_row >= HARNESS_ERRORS_IN_A_ROW:
                    stopped = "harness-errors"
    text = write_up(
        set_id,
        rows,
        cases_hash=cases_hash,
        baseline=None if baseline_set is None else baseline_set.name,
        stopped=stopped,
        commit=_commit(),
    )
    (folder / "write-up.md").write_text(text, encoding="utf-8")
    return folder
