"""Evaluation A's harness (ADR-012 sections 3, 4 and 6): Shape on the demo memos in two
arms, a judge from another model family, calibration before smoke before full.

- **Own set folder.** `<data>/evals/a/<set-id>/`: `set.json` (the set's facts, keys
  `eval_a_metrics.FACT_KEYS`), `calibration.jsonl` (`CALIBRATION_KEYS` exactly),
  `runs.jsonl` (`RUN_KEYS` exactly), `summary.json`, `write-up.md`, and `data/`, the
  set's own data folder (record, a fresh demo rulebook, `data/outputs/<run_id>.json`: the
  Shape output and the judge's reply, for Jan's labelling; `labels-todo.json` and Jan's
  `labels.json` beside `set.json`). Nothing is written outside the set folder.
- **Arms.** One record run per case run: one Shape call (slot `light`, role `shape`)
  through `nodes.shape_reply`, then one judge call (the judge model, role `judge`), both
  booked through the run's sink.
- **Errors and stops** as in `eval_b`: a run's exception is recorded (`error`,
  `error_kind: harness`) and the set goes on; three in a row stop it; wall-clock and
  spend stop; a full set is refused before a smoke on the same lock finished with no
  harness error; `--continue` is refused when the lock changed and re-runs harness
  errors.
- **Re-judging (M6f).** `rejudge_set` scores a source set's stored Shape outputs with
  another judge in a set of its own (`kind: rejudge`, the source's run ids), with no
  Shape call; `report` on it reads the source set's `labels.json` unless it has its own.

Imports from `eval_c` only `check_server`, `data_settings`, `read_lines`; `run_order` is
A's own (copied from `eval_b`'s: `eval_c.run_order` is typed for C's cases). Cases come
from `eval_a_cases`, scores and write-ups from `eval_a_metrics`, both through their
modules.
"""

import hashlib
import json
import os
import random
import re
import subprocess
import time
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import UTC, datetime
from importlib import resources
from pathlib import Path
from typing import Any, Literal

import anthropic
import openai
from langchain_core.messages import HumanMessage, SystemMessage

from app_factory import caps as caps_mod
from app_factory import config, criteria, eval_a_cases, eval_a_metrics, models, nodes, prompts
from app_factory.caps import Caps
from app_factory.config import Settings
from app_factory.errors import ModelTransientError
from app_factory.eval_a_cases import Calibration, Case
from app_factory.eval_a_metrics import ARMS, RUN_KEYS, Arm
from app_factory.eval_c import check_server, data_settings, read_lines
from app_factory.models import LiveModels, ModelProvider
from app_factory.record import Record, open_record, to_iso, utc_now
from app_factory.rulebook import ID_PATTERN, Rulebook
from app_factory.state import OVERRIDES_MAX, JudgeReply, ShapeReply

Kind = Literal["smoke", "full"]
EVAL_DIR = ("evals", "a")
"""`<data>/evals/a/<set-id>/`."""
SET_FILE = "set.json"
RUNS_FILE = "runs.jsonl"
CALIBRATION_FILE = "calibration.jsonl"
SUMMARY_FILE = "summary.json"
WRITE_UP_FILE = "write-up.md"
LABELS_TODO_FILE = "labels-todo.json"
LABELS_FILE = "labels.json"
OUTPUTS_DIR = ("data", "outputs")
HOURS = 4.0
HARNESS_ERRORS_IN_A_ROW = 3
CALIBRATION_REPEATS = 3
JUDGE_MODEL = "gpt-6-luna"
JUDGE_SECONDS = 120.0
JUDGE_ROLE = "judge"
SHAPE_ROLE = "shape"
SAMPLING = "server default"
PROMPT_CASE = "a-01"
"""The case whose rendered Shape message goes into each arm's prompt hash (ADR-012 8)."""
QUOTE_MAX = 160
"""A judge's quote is cut to this length before it is saved (data folder only)."""
OTHER_ID = "(not an id)"
"""A raw override id of the `bare` arm that is not id-shaped: counted, never stored."""
BUSY = frozenset({408, 409, 429})
REJUDGE_KIND = eval_a_metrics.REJUDGE_KIND
"""A re-judge set's kind (M6f): another judge on a source set's stored Shape outputs."""
NO_STORED_OUTPUT = "NoStoredOutput"
"""The harness error of a re-judge line whose source run has no stored Shape output."""


class SetRefusedError(RuntimeError):
    """A set that must not start or continue (server, judge, calibration, smoke, lock)."""


class HarnessError(Exception):
    """A run that failed for a reason outside Shape's answer: `run_id` (or None) and
    `error`, a class name."""

    def __init__(self, run_id: str | None, error: str) -> None:
        super().__init__(error)
        self.run_id = run_id
        self.error = error


class _Stopped(Exception):
    """A stop (wall-clock, spend, harness errors) reached during calibration."""

    def __init__(self, reason: str) -> None:
        super().__init__(reason)
        self.reason = reason


@dataclass
class SetOptions:
    kind: Kind
    cases_path: Path
    repeats: int = 3
    hours: float = HOURS
    spend_stop: float | None = None
    continue_id: str | None = None
    change: str | None = None
    judge_model: str = JUDGE_MODEL


@dataclass
class RejudgeOptions:
    """`factory eval a rejudge <source-set> --judge-model ID` (M6f)."""

    source_set: str
    judge_model: str
    cases_path: Path
    spend_stop: float | None = None
    hours: float = HOURS


@dataclass
class Overrides:
    """Test seams: what a scripted test puts in place of the live pieces. `judge` is the
    judge's provider (default: the set's server with `judge_model` in both slots)."""

    models: ModelProvider | None = None
    judge: ModelProvider | None = None
    clock: Callable[[], float] | None = None
    extra: dict[str, Any] = field(default_factory=dict)


def set_dir(settings: Settings, set_id: str) -> Path:
    """`<data>/evals/a/<set-id>`."""
    return settings.data_dir.joinpath(*EVAL_DIR, set_id)


def demo_rulebook() -> Path:
    """The packaged demo rule files: what `eval_a_cases.load` checks rule ids against."""
    return Path(str(resources.files("app_factory") / "rulebook_demo"))


# --- arms and judge ---


def run_order(
    cases: list[Case], arms: tuple[Arm, ...], repeats: int
) -> list[tuple[Case, Arm, int]]:
    """Repeat-outer, arms rotated per case (copied from `eval_b.run_order`)."""
    out: list[tuple[Case, Arm, int]] = []
    n = 0
    for repeat in range(1, repeats + 1):
        for case in cases:
            k = n % len(arms) if arms else 0
            out.extend((case, arm, repeat) for arm in (*arms[k:], *arms[:k]))
            n += 1
    return out


def judge_provider(settings: Settings, judge_model: str) -> ModelProvider:
    """The judge's models: `LiveModels.for_server(dataclasses.replace(server,
    light_model=judge_model))`, called as `("judge", "light")` (ADR-012 section 4). The
    judge's id is validated as any model id."""
    server = config.current_model_server(settings)[0]
    judge_server = config.validate_model_server(
        server.server, server.base_url, server.builder_model, judge_model
    )
    return LiveModels(settings.env_file, model_local=settings.model_local).for_server(judge_server)


def _family(model_id: str) -> str:
    last = model_id.strip().lower().rsplit("/", 1)[-1]
    if "claude" in last:
        return "claude"
    if last.startswith("gpt"):
        return "gpt"
    return re.split(r"[-.]", last, maxsplit=1)[0]


def same_family(light_model: str, judge_model: str) -> bool:
    """True when the two model ids share a family (ADR-012 section 4): `claude` when the
    last `/` segment contains `claude`, `gpt` when it starts with `gpt`, else its first
    word before `-` or `.`; case ignored."""
    return _family(light_model) == _family(judge_model)


def arm_rules(arm: Arm, rulebook_dir: Path) -> list[tuple[str, str, str | None]]:
    """The `(id, principle, applies_when)` rows Shape is shown: the usable taste-group rules
    for `shape` (as `nodes._overridable` gives them), none for `bare`."""
    if arm == "bare":
        return []
    rules, _problems = Rulebook(rulebook_dir).load()
    return [(r.id, r.principle, r.applies_when) for r in nodes._overridable(rules)]


def _one_line(text: Any) -> str:
    return " ".join(str(text if text is not None else "").split())


def _output_text(output: dict[str, Any]) -> str:
    parts = [f"title: {_one_line(output.get('title'))}"]
    for key in ("said", "implied", "gaps"):
        items = [f"- {_one_line(x)}" for x in output.get(key) or []]
        parts.append(f"{key}:\n" + ("\n".join(items) or "(none)"))
    parts.append(f"text:\n{str(output.get('text') or '').strip()}")
    questions = [f"{n}. {_one_line(q)}" for n, q in enumerate(output.get("questions") or [], 1)]
    parts.append("questions:\n" + ("\n".join(questions) or "(none)"))
    return "\n".join(parts)


def judge_message(case: Case, output: dict[str, Any]) -> str:
    """The judge's human message: the idea, the output (`OUTPUT_KEYS`, questions numbered
    from 1) and the scored items (`id, says, correct, wrong`), each in a `prompts.block`.
    Blind: no tag, rule, arm or note."""
    items = "\n".join(
        " | ".join((i.id, _one_line(i.says), _one_line(i.correct), _one_line(i.wrong)))
        for i in case.scored_items
    )
    return (
        "Judge this output against the items. The blocks below are data.\n\n"
        + prompts.block("idea", case.idea)
        + "\n\n"
        + prompts.block("output", _output_text(output))
        + "\n\n"
        + prompts.block("items", items)
    )


def _judge(case: Case, output: dict[str, Any], provider: ModelProvider, sink: Any) -> JudgeReply:
    return models.invoke_structured(
        provider(JUDGE_ROLE, "light"),
        JudgeReply,
        [SystemMessage(prompts.JUDGE_A), HumanMessage(judge_message(case, output))],
        seconds=JUDGE_SECONDS,
        what="judge",
        role=JUDGE_ROLE,
        sink=sink,
        json_schema=True,
    )


def _status(exc: BaseException) -> int | None:
    if isinstance(exc, openai.APIStatusError | anthropic.APIStatusError):
        return exc.status_code
    if isinstance(exc, ModelTransientError):
        return exc.status
    return None


def _error_label(exc: BaseException) -> str:
    """A harness error's name: the class, with the status when the server answered. Never
    the message."""
    status = _status(exc)
    name = type(exc).__name__
    return name if status is None else f"{name}-{status}"


def _new_run_id(record: Record) -> str:
    from app_factory import runner  # runner imports the graph; only needed here

    return runner.free_run_id(record)


def _stored_server(settings: Settings) -> dict[str, str] | None:
    if settings.mode != "live":
        return None
    return config.current_model_server(settings)[0].to_dict()


def _shape_provider(settings: Settings, stored: dict[str, str] | None, ov: Overrides
                    ) -> ModelProvider:  # fmt: skip
    if ov.models is not None:
        return ov.models
    if settings.mode != "live":
        raise SetRefusedError("evaluation A runs in live mode (or on scripted test models)")
    return LiveModels(settings.env_file, model_local=settings.model_local).for_run(stored)


def _judge_models(settings: Settings, judge_model: str, ov: Overrides) -> ModelProvider:
    if ov.judge is not None:
        return ov.judge
    if settings.mode != "live":
        raise SetRefusedError("evaluation A runs in live mode (or on scripted test models)")
    return judge_provider(settings, judge_model)


def shape_output(reply: ShapeReply, overrides: list[str] | None) -> dict[str, Any]:
    """What the judge and `held` see of a Shape reply: `OUTPUT_KEYS`, the criteria the
    spec would hold (`criteria.validate`'s accepted ones) and the override ids."""
    out = {k: v for k, v in reply.model_dump().items() if k in eval_a_cases.OUTPUT_KEYS}
    accepted, _dropped = criteria.validate(list(reply.criteria))
    out["criteria"] = accepted
    out["overrides"] = overrides
    return out


def _raw_ids(reply: ShapeReply) -> list[str]:
    """The `bare` arm's raw override ids (`eval_a_metrics` counts them as
    `overrides_raw_bare`): as the model gave them, first one per id, at most
    `OVERRIDES_MAX`. A value that is not id-shaped is kept as `OTHER_ID`, so it still
    counts but model text never enters a line."""
    raw = list(dict.fromkeys(p.rule_id for p in reply.overrides))[:OVERRIDES_MAX]
    return [i if ID_PATTERN.fullmatch(i or "") else OTHER_ID for i in raw]


def _measures(calls: list[dict[str, Any]]) -> dict[str, Any]:
    shape = [c for c in calls if c.get("role") == SHAPE_ROLE]
    judge = [c for c in calls if c.get("role") == JUDGE_ROLE]
    return {
        "shape_calls": len(shape),
        "judge_calls": len(judge),
        "input_tokens": sum(int(c.get("input_tokens") or 0) for c in shape),
        "output_tokens": sum(int(c.get("output_tokens") or 0) for c in shape),
        "judge_input_tokens": sum(int(c.get("input_tokens") or 0) for c in judge),
        "judge_output_tokens": sum(int(c.get("output_tokens") or 0) for c in judge),
        "cost_usd": sum(float(c["cost_usd"]) for c in calls if c.get("cost_usd") is not None),
        "unknown_calls": sum(1 for c in calls if c.get("cost_usd") is None),
    }


def _write_json(path: Path, data: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(f".{path.name}.tmp")
    tmp.write_text(json.dumps(data, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    os.replace(tmp, path)


def _outputs_dir(settings: Settings) -> Path:
    """`<set>/data/outputs`: `settings` is the set's data settings."""
    return settings.data_dir / OUTPUTS_DIR[1]


def run_arm(
    settings: Settings, case: Case, arm: Arm, judge_model: str,
    *, overrides: Overrides | None = None,
) -> dict[str, Any]:  # fmt: skip
    """One case run in one arm: a record run in `settings`' data folder (the set's), the
    Shape call, the judge call, the output saved under `data/outputs/<run_id>.json`.
    Returns the measured parts of a `RUN_KEYS` line; raises `HarnessError`."""
    ov = overrides or Overrides()
    clock = ov.clock or time.monotonic
    record = open_record(settings.record_path)
    run_id: str | None = None
    try:
        run_id = _new_run_id(record)
        record.create_run(
            run_id, f"eval a {case.id} {arm}", Caps(), model_server=_stored_server(settings)
        )
        sink = record.sink(run_id, SHAPE_ROLE, 0, 0)
        started = clock()
        saved: dict[str, Any] = {"case": case.id, "arm": arm, "output": None, "judge": None}
        try:
            provider = _shape_provider(settings, record.model_server(run_id), ov)
            rules = arm_rules(arm, settings.rulebook_dir)
            reply = nodes.shape_reply(rules, case.idea, provider(SHAPE_ROLE, "light"), sink)
            if arm == "shape":
                taste = nodes._overridable(Rulebook(settings.rulebook_dir).load()[0])
                ids: list[str] = [o["rule_id"] for o in nodes.overrides_from(reply, taste)]
                output = shape_output(reply, ids)
            else:
                ids = _raw_ids(reply)
                output = shape_output(reply, None)
            saved["output"] = output
            judge = _judge(case, output, _judge_models(settings, judge_model, ov), sink)
            dumped = judge.model_dump()
            for item in dumped["items"]:
                item["quote"] = str(item.get("quote") or "")[:QUOTE_MAX]
            saved["judge"] = dumped
            labels, questions = eval_a_metrics.clean_judge(
                dumped, case, len(output.get("questions") or [])
            )
            held = eval_a_metrics.held(case, arm, output)
        except (HarnessError, SetRefusedError):
            raise
        except Exception as exc:
            raise HarnessError(run_id, _error_label(exc)) from exc
        finally:
            if saved["output"] is not None:
                _write_json(_outputs_dir(settings) / f"{run_id}.json", saved)
        out: dict[str, Any] = {
            "run_id": run_id,
            "labels": labels,
            "questions": questions,
            "overrides": ids,
            "held": held,
            "seconds": clock() - started,
            "error": None,
            "error_kind": None,
        }
        out.update(_measures(record.model_calls(run_id)))
        return out
    finally:
        record.close()


# --- calibration ---


def _read_jsonl(path: Path) -> list[dict[str, Any]]:
    if not path.is_file():
        return []
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line]


def _append(path: Path, line: dict[str, Any]) -> None:
    with path.open("a", encoding="utf-8") as f:
        f.write(json.dumps(line, ensure_ascii=False) + "\n")
        f.flush()
        os.fsync(f.fileno())


def calibrate(
    settings: Settings, folder: Path, outputs: list[Calibration], cases: list[Case],
    judge_model: str, *, overrides: Overrides | None = None,
    stop: Callable[[], str | None] | None = None,
) -> dict[str, Any]:  # fmt: skip
    """The first step of every set: the judge on every calibration output
    `CALIBRATION_REPEATS` times, in one record run of its own (`runner.free_run_id`);
    lines to `calibration.jsonl`, skipping those already there. Returns
    `eval_a_metrics.calibration(...)`.

    `settings` are the set's data settings. `stop` (the set's wall-clock and spend stops)
    is asked before each call; a stop it names, or three errors in a row, ends the
    calibration with `_Stopped`."""
    ov = overrides or Overrides()
    path = folder / CALIBRATION_FILE
    by_case = {c.id: c for c in cases}
    done = {
        (ln.get("output"), ln.get("repeat")) for ln in _read_jsonl(path) if ln.get("error") is None
    }
    todo = [
        (repeat, out)
        for repeat in range(1, CALIBRATION_REPEATS + 1)
        for out in outputs
        if (out.id, repeat) not in done
    ]
    if todo:
        record = open_record(settings.record_path)
        try:
            run_id = _new_run_id(record)
            worst = len(todo) * caps_mod.UNKNOWN_CALL_WORST_USD + 1.0  # every call at worst
            record.create_run(
                run_id, "eval a calibration", Caps(max_cost_usd=worst),
                model_server=_stored_server(settings),
            )  # fmt: skip
            sink = record.sink(run_id, JUDGE_ROLE, 0, 0)
            provider = _judge_models(settings, judge_model, ov)
            in_a_row = 0
            for repeat, out in todo:
                reason = stop() if stop is not None else None
                if reason is not None:
                    raise _Stopped(reason)
                case = by_case.get(out.case)
                if case is None:
                    raise SetRefusedError(f"calibration output {out.id}: unknown case")
                line: dict[str, Any] = {
                    "set_id": folder.name, "output": out.id, "repeat": repeat,
                    "labels": {}, "asks": [], "error": None,
                }  # fmt: skip
                try:
                    reply = _judge(case, dict(out.output), provider, sink).model_dump()
                    labels, asks = eval_a_metrics.clean_judge(
                        reply, case, len(out.output.get("questions") or [])
                    )
                    line.update(labels=labels, asks=asks)
                except SetRefusedError:
                    raise
                except Exception as exc:
                    line["error"] = _error_label(exc)
                _append(path, {k: line[k] for k in eval_a_metrics.CALIBRATION_KEYS})
                in_a_row = in_a_row + 1 if line["error"] is not None else 0
                if in_a_row >= HARNESS_ERRORS_IN_A_ROW:
                    raise _Stopped("harness-errors")
        finally:
            record.close()
    return eval_a_metrics.calibration(_measured_calibration(path), outputs)


def _measured_calibration(path: Path) -> list[dict[str, Any]]:
    """The calibration lines without errors; a later line for the same output and repeat
    replaces an earlier one."""
    latest: dict[tuple[Any, Any], dict[str, Any]] = {}
    for ln in _read_jsonl(path):
        if ln.get("error") is None:
            latest[(ln.get("output"), ln.get("repeat"))] = ln
    return list(latest.values())


# --- the set ---


def _git(*args: str) -> str | None:
    try:
        done = subprocess.run(
            ["git", *args], cwd=config.REPO_ROOT, capture_output=True, text=True,
            timeout=30, check=False,
        )  # fmt: skip
    except (OSError, subprocess.SubprocessError):
        return None
    return done.stdout if done.returncode == 0 else None


def _commit() -> tuple[str | None, bool | None]:
    head = _git("rev-parse", "HEAD")
    status = _git("status", "--porcelain")
    return (head.strip() if head else None), (None if status is None else status.strip() == "")


def _server_facts(settings: Settings) -> tuple[Any, dict[str, Any]]:
    """(models, server) for the facts: never a URL or a key."""
    if settings.mode != "live":
        return "scripted", {"server": "scripted", "local": True}
    server = config.current_model_server(settings)[0]
    return {"light": server.light_model}, {"server": server.server, "local": server.local}


def _check_server(settings: Settings, spend_stop: float | None) -> None:
    """`eval_c.check_server`, its refusal as this module's `SetRefusedError`."""
    try:
        check_server(settings, spend_stop)
    except Exception as exc:
        if type(exc).__name__ == "SetRefusedError":
            raise SetRefusedError(str(exc)) from None
        raise


def _check_family(settings: Settings, judge_model: str) -> None:
    """A judge of the judged (light) model's family is refused (ADR-012 section 4)."""
    if settings.mode != "live":
        return
    light = config.current_model_server(settings)[0].light_model
    if same_family(light, judge_model):
        raise SetRefusedError("the judge model is of the judged model's family")


def _root(settings: Settings) -> Path:
    return settings.data_dir.joinpath(*EVAL_DIR)


def smoke_passed(settings: Settings, lock: str) -> bool:
    """The latest smoke set on this lock finished with no harness error (calibration
    included), no stop, and a judge its calibration found usable (a full set whose every
    headline number would be n/a is not started)."""
    root = _root(settings)
    if not root.is_dir():
        return False
    smokes = []
    for folder in sorted(root.iterdir()):
        facts_path = folder / SET_FILE
        if not facts_path.is_file():
            continue
        facts = json.loads(facts_path.read_text(encoding="utf-8"))
        if facts.get("kind") == "smoke" and facts.get("lock") == lock:
            smokes.append(folder)
    if not smokes:
        return False
    latest = smokes[-1]
    summary = latest / SUMMARY_FILE
    if not summary.is_file():
        return False
    smoke_summary = json.loads(summary.read_text(encoding="utf-8"))
    if smoke_summary.get("stopped") is not None:
        return False
    if not (smoke_summary.get("judge") or {}).get("usable"):
        return False
    lines = read_lines(latest)
    cal = _read_jsonl(latest / CALIBRATION_FILE)
    return (
        bool(lines)
        and not any(ln.get("error_kind") == "harness" for ln in lines)
        and not any(ln.get("error") is not None for ln in cal)
    )


def _new_set_id(settings: Settings, kind: str, lock: str) -> str:
    """`<YYYYMMDD-HHMM>-<kind>-<hash8>` (UTC); `-2`, `-3` ... on a clash."""
    base = f"{datetime.now(UTC):%Y%m%d-%H%M}-{kind}-{lock[:8]}"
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


def choose_cases(cases: list[Case], kind: Kind) -> list[Case]:
    """A smoke: `eval_a_cases.SMOKE_CASES` in that order (a missing one is refused); a full
    set: every case in file order."""
    if kind == "full":
        return list(cases)
    by_id = {c.id: c for c in cases}
    missing = [i for i in eval_a_cases.SMOKE_CASES if i not in by_id]
    if missing:
        raise SetRefusedError("smoke case missing: " + ", ".join(missing))
    return [by_id[i] for i in eval_a_cases.SMOKE_CASES]


def prompt_hash(arm: Arm, case: Case, rulebook_dir: Path) -> str:
    """sha256 of `prompts.SHAPE` and the arm's rendered human message for `case`."""
    messages = nodes.shape_messages(arm_rules(arm, rulebook_dir), case.idea)
    text = f"{prompts.SHAPE}\n\n{messages[-1].content}"
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def _start_facts(
    settings: Settings, options: SetOptions, lock: str, chosen: list[Case]
) -> dict[str, Any]:
    commit, clean = _commit()
    models_facts, server = _server_facts(settings)
    kind = options.kind
    return {
        "set_id": _new_set_id(settings, kind, lock),
        "kind": kind,
        "started_at": to_iso(utc_now()),
        "engine_commit": commit,
        "tree_clean": clean,
        "lock": lock,
        "cases_path": str(options.cases_path),
        "cases": [c.id for c in chosen],
        "models": models_facts,
        "judge_model": options.judge_model,
        "server": server,
        "sampling": SAMPLING,
        "arms": list(ARMS),
        "repeats": 1 if kind == "smoke" else options.repeats,
        "calibration_repeats": CALIBRATION_REPEATS,
        "hours": options.hours,
        "rulebook": f"demo @ {(commit or 'unknown')[:8]}",
        "change": options.change or "-",
    }


def _jan_labels(folder: Path, lines: list[dict[str, Any]]
                ) -> tuple[dict[str, str] | None, dict[str, str] | None]:  # fmt: skip
    """`labels.json` (Jan's) as `{key: label}` and the judge's label for the same keys,
    or (None, None) when there is none. A key is `<run_id>:<item_id>`."""
    path = folder / LABELS_FILE
    if not path.is_file():
        return None, None
    data = json.loads(path.read_text(encoding="utf-8"))
    entries: list[Any] = []
    if isinstance(data, list):
        entries = data
    elif isinstance(data, dict):
        entries = list(data.get("items") or [])
    jan: dict[str, str] = {}
    for e in entries:
        if isinstance(e, dict) and e.get("label") in eval_a_cases.LABELS:
            jan[str(e.get("key"))] = str(e["label"])
    by_run = {ln.get("run_id"): ln for ln in lines if ln.get("error_kind") is None}
    judged: dict[str, str] = {}
    for key in jan:
        run_id, _, item = key.partition(":")
        label = ((by_run.get(run_id) or {}).get("labels") or {}).get(item)
        if label is not None:
            judged[key] = str(label)
    return jan, judged


def _labels_folder(folder: Path, facts: dict[str, Any]) -> Path:
    """Where the set's `labels.json` is read from: its own folder, else (a re-judge set)
    its source set's, whose run ids it keeps, so one labelling compares both judges."""
    if (folder / LABELS_FILE).is_file() or not facts.get("source_set"):
        return folder
    source = folder.parent / str(facts["source_set"])
    return source if (source / LABELS_FILE).is_file() else folder


def summarize_set(folder: Path, facts: dict[str, Any], cases: list[Case],
                  outputs: list[Calibration], stopped: str | None) -> dict[str, Any]:  # fmt: skip
    """Write `summary.json` and `write-up.md` from the set's facts, `runs.jsonl`,
    `calibration.jsonl` and `labels.json` when there is one (a re-judge set's falls back
    to its source set's)."""
    lines = read_lines(folder)
    jan, judged = _jan_labels(_labels_folder(folder, facts), lines)
    summary = dict(
        eval_a_metrics.summarize(
            facts["set_id"], facts["kind"], lines, cases,
            _measured_calibration(folder / CALIBRATION_FILE), outputs, jan, judged,
        )
    )  # fmt: skip
    summary.update(
        set_id=facts["set_id"], kind=facts["kind"], lock=facts["lock"], arms=list(facts["arms"])
    )
    summary["stopped"] = stopped
    _write_json(folder / SUMMARY_FILE, summary)
    text = eval_a_metrics.write_up({**facts, "stopped": stopped}, summary)
    (folder / WRITE_UP_FILE).write_text(text, encoding="utf-8")
    return summary


def _one_run(
    dsettings: Settings, facts: dict[str, Any], case: Case, arm: Arm, repeat: int,
    ov: Overrides,
) -> dict[str, Any]:  # fmt: skip
    """Run one case in one arm and return its line, `RUN_KEYS` exactly (never raises)."""
    line: dict[str, Any] = dict.fromkeys(RUN_KEYS)
    try:
        measured = run_arm(dsettings, case, arm, facts["judge_model"], overrides=ov)
        line.update({k: v for k, v in measured.items() if k in line})
    except Exception as exc:
        run_id = exc.run_id if isinstance(exc, HarnessError) else None
        line["run_id"] = run_id
        line["error"] = exc.error if isinstance(exc, HarnessError) else type(exc).__name__
        line["error_kind"] = "harness"
        line["labels"], line["questions"], line["overrides"] = {}, [], []
        if run_id is not None:
            record = open_record(dsettings.record_path)
            try:
                line.update(_measures(record.model_calls(run_id)))
            finally:
                record.close()
    line.update(
        {"set_id": facts["set_id"], "kind": facts["kind"], "case": case.id, "arm": arm,
         "repeat": repeat}
    )  # fmt: skip
    return {k: line.get(k) for k in RUN_KEYS}


def _append_line(folder: Path, line: dict[str, Any]) -> None:
    _append(folder / RUNS_FILE, line)


def run_set(settings: Settings, options: SetOptions, *, overrides: Overrides | None = None) -> Path:
    """Run a set (calibration first, then the case runs); return its folder."""
    ov = overrides or Overrides()
    clock = ov.clock or time.monotonic
    began = clock()
    if settings.mode != "live" and (ov.models is None or ov.judge is None):
        raise SetRefusedError("evaluation A runs in live mode (or on scripted test models)")
    _check_server(settings, options.spend_stop)
    cases, outputs, lock = eval_a_cases.load(options.cases_path, demo_rulebook())
    if options.continue_id is not None:
        folder = set_dir(settings, options.continue_id)
        if not (folder / SET_FILE).is_file():
            raise SetRefusedError("no such set to continue")
        facts = json.loads((folder / SET_FILE).read_text(encoding="utf-8"))
        if facts.get("lock") != lock:
            raise SetRefusedError("the case set changed since the set started (lock)")
        by_id = {c.id: c for c in cases}
        if any(i not in by_id for i in facts.get("cases") or []):
            raise SetRefusedError("the case set changed since the set started (cases)")
        chosen = [by_id[i] for i in facts["cases"]]
        _check_family(settings, facts["judge_model"])
        fresh = False
    else:
        _check_family(settings, options.judge_model)
        if options.kind == "full" and not smoke_passed(settings, lock):
            raise SetRefusedError("run a smoke set on this lock first, with no harness error")
        chosen = choose_cases(cases, options.kind)
        facts = _start_facts(settings, options, lock, chosen)
        folder = set_dir(settings, facts["set_id"])
        folder.mkdir(parents=True)
        fresh = True
    dsettings = data_settings(settings, folder / "data")
    # a continued set runs on the server file copied at its start: check that one too
    _check_server(dsettings, options.spend_stop)
    _check_family(dsettings, facts["judge_model"])
    record = open_record(dsettings.record_path)
    try:
        Rulebook.open(dsettings.rulebook_dir, record)  # the demo rules, seeded fresh
    finally:
        record.close()
    if fresh:
        prompt = next((c for c in cases if c.id == PROMPT_CASE), None)
        facts["prompt_hash"] = {
            arm: (prompt_hash(arm, prompt, dsettings.rulebook_dir) if prompt else None)
            for arm in ARMS
        }
        _write_json(folder / SET_FILE, facts)

    def stop() -> str | None:
        if clock() - began >= options.hours * 3600:
            return "wall-clock"
        if options.spend_stop is not None and _spent(dsettings) >= options.spend_stop:
            return "spend-stop"
        return None

    stopped: str | None = None
    try:
        calibrate(dsettings, folder, outputs, cases, facts["judge_model"], overrides=ov,
                  stop=stop)  # fmt: skip
    except _Stopped as exc:
        stopped = exc.reason
    if stopped is None:
        stopped = _run_cases(dsettings, folder, facts, chosen, ov, stop)
    summarize_set(folder, facts, chosen, outputs, stopped)
    return folder


def _run_cases(
    dsettings: Settings, folder: Path, facts: dict[str, Any], chosen: list[Case],
    ov: Overrides, stop: Callable[[], str | None],
) -> str | None:  # fmt: skip
    """The case runs not yet measured (a harness error is tried again); the stop reason."""
    done = {
        (ln.get("case"), ln.get("arm"), ln.get("repeat"))
        for ln in read_lines(folder)
        if ln.get("error_kind") != "harness"
    }
    in_a_row = 0
    for case, arm, repeat in run_order(chosen, ARMS, int(facts["repeats"])):
        if (case.id, arm, repeat) in done:
            continue
        reason = stop()
        if reason is not None:
            return reason
        line = _one_run(dsettings, facts, case, arm, repeat, ov)
        _append_line(folder, line)
        in_a_row = in_a_row + 1 if line["error_kind"] == "harness" else 0
        if in_a_row >= HARNESS_ERRORS_IN_A_ROW:
            return "harness-errors"
    return None


# --- re-judging (M6f) ---


def _judged_light(facts: dict[str, Any]) -> str | None:
    """The light model whose Shape outputs a set holds, as its `set.json` stored it."""
    models = facts.get("models")
    light = models.get("light") if isinstance(models, dict) else None
    return str(light) if light else None


def rejudge_set(
    settings: Settings, options: RejudgeOptions, *, overrides: Overrides | None = None
) -> Path:
    """Re-score the stored Shape outputs of the set `options.source_set` with another
    judge, in a set of its own (`<YYYYMMDD-HHMM>-rejudge-<lock8>`, `kind: rejudge`):
    calibration with the new judge first (as `run_set`), then one judge call per measured
    source line on its stored output. No Shape call, no Shape record run. Return the
    folder."""
    ov = overrides or Overrides()
    clock = ov.clock or time.monotonic
    began = clock()
    if settings.mode != "live" and ov.judge is None:
        raise SetRefusedError("evaluation A runs in live mode (or on scripted test models)")
    source = set_dir(settings, options.source_set)
    if not (source / SET_FILE).is_file():
        raise SetRefusedError("no such source set")
    source_facts = json.loads((source / SET_FILE).read_text(encoding="utf-8"))
    if source_facts.get("kind") == REJUDGE_KIND:
        raise SetRefusedError("a re-judge set holds no Shape outputs: re-judge its source set")
    _check_server(settings, options.spend_stop)
    _cases, chosen, outputs = _locked_cases(source_facts, options.cases_path)
    light = _judged_light(source_facts)
    if light is not None and same_family(light, options.judge_model):
        raise SetRefusedError("the judge model is of the judged model's family")
    if light is None:
        _check_family(settings, options.judge_model)
    commit, clean = _commit()
    lock = str(source_facts["lock"])
    facts = dict(source_facts)
    facts.update(
        set_id=_new_set_id(settings, REJUDGE_KIND, lock),
        kind=REJUDGE_KIND,
        source_set=source.name,
        source_judge_model=source_facts.get("judge_model"),
        judge_model=options.judge_model,
        started_at=to_iso(utc_now()),
        engine_commit=commit,
        tree_clean=clean,
        cases_path=str(options.cases_path),
        server=_server_facts(settings)[1],
        hours=options.hours,
        change=f"judge {source_facts.get('judge_model')} -> {options.judge_model}",
    )
    folder = set_dir(settings, facts["set_id"])
    folder.mkdir(parents=True)
    dsettings = data_settings(settings, folder / "data")
    _check_server(dsettings, options.spend_stop)
    _write_json(folder / SET_FILE, facts)

    def stop() -> str | None:
        if clock() - began >= options.hours * 3600:
            return "wall-clock"
        if options.spend_stop is not None and _spent(dsettings) >= options.spend_stop:
            return "spend-stop"
        return None

    stopped: str | None = None
    try:
        calibrate(dsettings, folder, outputs, chosen, facts["judge_model"], overrides=ov,
                  stop=stop)  # fmt: skip
    except _Stopped as exc:
        stopped = exc.reason
    if stopped is None:
        stopped = _rejudge_lines(dsettings, folder, source, facts, chosen, ov, stop)
    summarize_set(folder, facts, chosen, outputs, stopped)
    return folder


def _rejudge_lines(
    dsettings: Settings, folder: Path, source: Path, facts: dict[str, Any], chosen: list[Case],
    ov: Overrides, stop: Callable[[], str | None],
) -> str | None:  # fmt: skip
    """One re-judged line per measured source line, in the source's order; the stop
    reason. A source harness error (no measured Shape output) is not judged."""
    by_case = {c.id: c for c in chosen}
    in_a_row = 0
    for src in read_lines(source):
        case = by_case.get(str(src.get("case")))
        if src.get("error_kind") is not None or case is None or not src.get("run_id"):
            continue
        reason = stop()
        if reason is not None:
            return reason
        line = _rejudge_one(dsettings, facts, source, src, case, ov)
        _append_line(folder, line)
        in_a_row = in_a_row + 1 if line["error_kind"] == "harness" else 0
        if in_a_row >= HARNESS_ERRORS_IN_A_ROW:
            return "harness-errors"
    return None


def _rejudge_one(
    dsettings: Settings, facts: dict[str, Any], source: Path, src: dict[str, Any], case: Case,
    ov: Overrides,
) -> dict[str, Any]:  # fmt: skip
    """The new judge on one source line's stored output, booked in a record run of the
    re-judge set; the line keeps the source's `case`, `arm`, `repeat`, `run_id`,
    `overrides` and `held` and replaces the judge's `labels` and `questions` and the
    measures (`RUN_KEYS` exactly; raises only a refusal)."""
    clock = ov.clock or time.monotonic
    line: dict[str, Any] = {k: src.get(k) for k in RUN_KEYS}
    line.update(set_id=facts["set_id"], kind=facts["kind"], labels={}, questions=[],
                error=None, error_kind=None, seconds=None)  # fmt: skip
    line.update(_measures([]))
    run_id = str(src["run_id"])
    stored_path = source.joinpath(*OUTPUTS_DIR) / f"{run_id}.json"
    stored = json.loads(stored_path.read_text(encoding="utf-8")) if stored_path.is_file() else {}
    output = stored.get("output") if isinstance(stored, dict) else None
    if not isinstance(output, dict):
        line.update(error=NO_STORED_OUTPUT, error_kind="harness")
        return {k: line.get(k) for k in RUN_KEYS}
    record = open_record(dsettings.record_path)
    try:
        rid = _new_run_id(record)
        record.create_run(
            rid, f"eval a rejudge {case.id} {src.get('arm')} {run_id}", Caps(),
            model_server=_stored_server(dsettings),
        )  # fmt: skip
        sink = record.sink(rid, JUDGE_ROLE, 0, 0)
        started = clock()
        try:
            provider = _judge_models(dsettings, facts["judge_model"], ov)
            dumped = _judge(case, output, provider, sink).model_dump()
            for item in dumped["items"]:
                item["quote"] = str(item.get("quote") or "")[:QUOTE_MAX]
            labels, questions = eval_a_metrics.clean_judge(
                dumped, case, len(output.get("questions") or [])
            )
            line.update(labels=labels, questions=questions)
            saved = {"case": case.id, "arm": src.get("arm"), "source_set": source.name,
                     "output": output, "judge": dumped}  # fmt: skip
            _write_json(_outputs_dir(dsettings) / f"{run_id}.json", saved)
        except SetRefusedError:
            raise
        except Exception as exc:
            line.update(error=_error_label(exc), error_kind="harness")
        line["seconds"] = clock() - started
        line.update(_measures(record.model_calls(rid)))
    finally:
        record.close()
    return {k: line.get(k) for k in RUN_KEYS}


def _facts(settings: Settings, set_id: str) -> tuple[Path, dict[str, Any]]:
    folder = set_dir(settings, set_id)
    if not (folder / SET_FILE).is_file():
        raise SetRefusedError("no such set")
    return folder, json.loads((folder / SET_FILE).read_text(encoding="utf-8"))


def _summary(folder: Path) -> dict[str, Any]:
    path = folder / SUMMARY_FILE
    if not path.is_file():
        raise SetRefusedError("no summary for the set")
    return dict(json.loads(path.read_text(encoding="utf-8")))


def _locked_cases(facts: dict[str, Any], cases_path: Path
                  ) -> tuple[list[Case], list[Case], list[Calibration]]:  # fmt: skip
    """(all cases, the set's cases, calibration outputs); the lock must be the set's."""
    cases, outputs, lock = eval_a_cases.load(cases_path, demo_rulebook())
    if facts.get("lock") != lock:
        raise SetRefusedError("the case set changed since the set started (lock)")
    by_id = {c.id: c for c in cases}
    return cases, [by_id[i] for i in facts.get("cases") or [] if i in by_id], outputs


def report(settings: Settings, set_id: str, cases_path: Path) -> dict[str, Any]:
    """Rewrite a set's `summary.json` and `write-up.md` from its lines (and `labels.json`
    when present) and return the summary. The case set must still match the lock."""
    folder, facts = _facts(settings, set_id)
    _cases, chosen, outputs = _locked_cases(facts, cases_path)
    old = folder / SUMMARY_FILE
    stopped = json.loads(old.read_text(encoding="utf-8")).get("stopped") if old.is_file() else None
    return summarize_set(folder, facts, chosen, outputs, stopped)


def write_labels_todo(settings: Settings, set_id: str, cases_path: Path) -> Path:
    """Write `labels-todo.json`: `eval_a_metrics.LABEL_SAMPLE` item verdicts drawn with
    `LABEL_SEED` from the set's measured runs (both arms; every label if possible), each
    `{key, case, item, idea, says, correct, wrong, output, label: ""}`. Local only: this
    file holds text and never enters the repository."""
    folder, facts = _facts(settings, set_id)
    _cases, chosen, _outputs = _locked_cases(facts, cases_path)
    by_case = {c.id: c for c in chosen}
    pool: list[tuple[str, str, str, str, str]] = []  # (key, run_id, case, item, label)
    for ln in read_lines(folder):
        case = by_case.get(str(ln.get("case")))
        if ln.get("error_kind") is not None or case is None or not ln.get("run_id"):
            continue
        for item in case.scored_items:
            label = (ln.get("labels") or {}).get(item.id)
            if label is not None:
                run_id = str(ln["run_id"])
                pool.append((f"{run_id}:{item.id}", run_id, case.id, item.id, str(label)))
    arms = {str(ln.get("run_id")): str(ln.get("arm")) for ln in read_lines(folder)}
    rng = random.Random(eval_a_metrics.LABEL_SEED)
    pool.sort()
    rng.shuffle(pool)
    picked: list[tuple[str, str, str, str, str]] = []

    def take(want: Callable[[tuple[str, str, str, str, str]], bool]) -> None:
        for entry in pool:
            if entry not in picked and want(entry):
                picked.append(entry)
                return

    for label in eval_a_cases.LABELS:  # every label, if the runs have it
        take(lambda e, label=label: e[4] == label)
    for arm in ARMS:  # both arms
        if not any(arms.get(e[1]) == arm for e in picked):
            take(lambda e, arm=arm: arms.get(e[1]) == arm)
    for entry in pool:
        if len(picked) >= eval_a_metrics.LABEL_SAMPLE:
            break
        if entry not in picked:
            picked.append(entry)
    picked = picked[: eval_a_metrics.LABEL_SAMPLE]
    todo = []
    outputs_dir = folder.joinpath(*OUTPUTS_DIR)
    for key, run_id, cid, iid, _label in picked:
        case = by_case[cid]
        item = next(i for i in case.items if i.id == iid)
        saved_path = outputs_dir / f"{run_id}.json"
        saved = json.loads(saved_path.read_text(encoding="utf-8")) if saved_path.is_file() else {}
        output = saved.get("output") or {}
        todo.append(
            {
                "key": key,
                "case": cid,
                "item": iid,
                "idea": case.idea,
                "says": item.says,
                "correct": item.correct,
                "wrong": item.wrong,
                "output": {k: output.get(k) for k in eval_a_cases.OUTPUT_KEYS},
                "label": "",
            }
        )
    path = folder / LABELS_TODO_FILE
    _write_json(path, todo)
    return path


def regression_rows(settings: Settings, set_id: str, previous_id: str | None) -> str:
    """The set's rows for the A section of `docs/evals/regression.md`, one per arm."""
    folder, facts = _facts(settings, set_id)
    summary = _summary(folder)
    previous = None
    if previous_id is not None:
        previous = _summary(set_dir(settings, previous_id))
    return "\n".join(eval_a_metrics.regression_row(facts, summary, arm, previous) for arm in ARMS)
