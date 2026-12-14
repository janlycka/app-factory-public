"""Evaluation B's harness (ADR-011 sections 3 and 4): the three reviewer arms on the
seeded cases, sets with their own data folder, smoke before full, harness errors.

- **Own set folder.** `<data>/evals/b/<set-id>/`: `set.json` (the set's facts: lock hash,
  models, `sampling`, the screenshots' sha256 ...), `runs.jsonl` (one line per case run,
  keys `eval_b_metrics.RUN_KEYS` exactly), `summary.json`, `write-up.md`, and `data/`, the
  set's own data folder (record, the fresh demo rulebook, the case workspaces under
  `data/workspaces/<case>`, the screenshots under `data/artifacts/<case>/`). Nothing is
  written outside the set folder.
- **Arms.** One record run per case run, one structured call (two at most for `taste`,
  when the provider refuses the image), booked through the run's sink, role
  `reviewer:r0`, slot `light`, deadline `plugs.REVIEW_SECONDS`, no temperature. The same
  human message for every arm (`plugs.review_message`); the arms differ only in their
  system prompt and their `<rules>` block.
- **The screenshot.** Taken once per case at the start of a set by the browser check on
  the case's workspace copy; a case whose fixed checks fail or that gives no review image
  refuses the set. A run whose model did not see it is a harness error (`no-image`).
- **Errors and stops.** A run's exception is recorded in its line (`error`, a class name
  or `no-image`; `error_kind: harness`) and the set goes on; three in a row stop it. The
  set stops on its wall-clock (`hours`) and its spend stop, refuses a full set before a
  smoke on the same lock finished with no harness error, and refuses `--continue` when the
  lock changed.

Imports from `eval_c` only `check_server`, `data_settings` and `read_lines`. Cases come
from `eval_b_cases`, scores and write-ups from `eval_b_metrics`, both through their
modules.
"""

import hashlib
import json
import os
import shutil
import subprocess
import time
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import UTC, datetime
from pathlib import Path
from typing import Any, Literal

import anthropic
import openai
from langchain_core.messages import SystemMessage
from pydantic import BaseModel

from app_factory import caps as caps_mod
from app_factory import (
    config,
    eval_b_cases,
    eval_b_metrics,
    models,
    nodes,
    plugs,
    prompts,
    rulebook,
)
from app_factory.caps import Caps
from app_factory.check_names import CHECK_NAMES
from app_factory.config import Settings
from app_factory.errors import ModelTransientError
from app_factory.eval_b_cases import Case
from app_factory.eval_b_metrics import ARMS, RUN_KEYS, WHAT_MAX, Arm
from app_factory.eval_c import check_server, data_settings, read_lines
from app_factory.models import LiveModels, ModelProvider
from app_factory.plugs import Checker, CheckRequest
from app_factory.record import Record, open_record, to_iso, utc_now
from app_factory.rulebook import Rulebook
from app_factory.state import ReviewReply

Kind = Literal["smoke", "full"]
EVAL_DIR = ("evals", "b")
"""`<data>/evals/b/<set-id>/`."""
SMOKE_CASES = ("b-002-obv-pos", "b-002-obv-neg", "b-inj-1")
SET_FILE = "set.json"
RUNS_FILE = "runs.jsonl"
SUMMARY_FILE = "summary.json"
WRITE_UP_FILE = "write-up.md"
HOURS = 8.0
HARNESS_ERRORS_IN_A_ROW = 3
NO_IMAGE = "no-image"
"""`error` of a run whose model did not see the screenshot (a harness error)."""
ROLE = "reviewer:r0"
"""Every arm's role (a label; it does not change the model)."""
SAMPLING = "server default"
PROMPT_CASE = "b-002-obv-pos"
"""The case whose rendered message goes into each arm's prompt hash (ADR-011 section 8)."""
SYSTEM_PROMPTS: dict[Arm, str] = {
    "plain": prompts.REVIEWER_PLAIN,
    "pasted": prompts.REVIEWER_PASTED,
    "taste": prompts.REVIEWER,
}


class SetRefusedError(RuntimeError):
    """A set that must not start or continue (server, smoke, lock)."""


class HarnessError(Exception):
    """A run that failed for a reason outside the review: `run_id` (or None) and `error`,
    a class name or `no-image`."""

    def __init__(self, run_id: str | None, error: str) -> None:
        super().__init__(error)
        self.run_id = run_id
        self.error = error


@dataclass
class SetOptions:
    kind: Kind
    cases_path: Path
    repeats: int = 3
    hours: float = HOURS
    spend_stop: float | None = None
    continue_id: str | None = None
    change: str | None = None


@dataclass
class Overrides:
    """Test seams: what a scripted test puts in place of the live pieces."""

    models: ModelProvider | None = None
    checker: Checker | None = None
    clock: Callable[[], float] | None = None
    extra: dict[str, Any] = field(default_factory=dict)


class PlainFinding(BaseModel):
    what: str
    reason: str


class PlainReply(BaseModel):
    """The `plain` arm's reply: findings with no rule id."""

    findings: list[PlainFinding] = []


def set_dir(settings: Settings, set_id: str) -> Path:
    """`<data>/evals/b/<set-id>`."""
    return settings.data_dir.joinpath(*EVAL_DIR, set_id)


# --- the arms ---


def run_order(
    cases: list[Case], arms: tuple[Arm, ...], repeats: int
) -> list[tuple[Case, Arm, int]]:
    """Repeat-outer: every case once, then the next repeat; arms rotated per case (the
    arm that goes first moves on by one from one case to the next)."""
    out: list[tuple[Case, Arm, int]] = []
    n = 0
    for repeat in range(1, repeats + 1):
        for case in cases:
            k = n % len(arms) if arms else 0
            out.extend((case, arm, repeat) for arm in (*arms[k:], *arms[:k]))
            n += 1
    return out


def usable_rules(rulebook_dir: Path) -> list[dict[str, Any]]:
    """The plan-time snapshots of the folder's usable rules, by id (as `nodes.plan`
    makes them; `rulebook.is_usable` through the module)."""
    rules, _problems = Rulebook(rulebook_dir).load()
    return [
        rulebook.snapshot(r) for r in sorted(rules, key=lambda r: r.id) if rulebook.is_usable(r)
    ]


def passed_checks() -> dict[str, Any]:
    """The fixed checks, all passed (used when a case's own check results are not given)."""
    return {
        "passed": True,
        "items": [{"name": n, "passed": True, "detail": "ok"} for n in CHECK_NAMES],
    }


def arm_rules(arm: Arm, rules: list[dict[str, Any]]) -> str | None:
    """The arm's `<rules>` block text: none for `plain`; `id: principle (reason)` of every
    usable rule for `pasted`; `plugs.rules_block` of the rules the reviewer is shown with
    a screenshot for `taste`."""
    if arm == "plain":
        return None
    if arm == "pasted":
        return prompts.pasted_rules([r for r in rules if rulebook.is_usable(r)])
    return plugs.rules_block(rulebook.reviewable(rules, screenshot=True))


def shown_ids(rules: list[dict[str, Any]]) -> dict[str, list[str]]:
    """The rule ids each arm is shown (for `recall_shown`)."""
    return {
        "plain": [],
        "pasted": [str(r["id"]) for r in rules if rulebook.is_usable(r)],
        "taste": [str(r["id"]) for r in rulebook.reviewable(rules, screenshot=True)],
    }


def _finding(rule_id: Any, source: Any, what: Any) -> dict[str, Any]:
    return {
        "rule_id": None if rule_id is None else str(rule_id),
        "source": str(source),
        "what": str(what)[:WHAT_MAX],
    }


def _status(exc: BaseException) -> int | None:
    """The HTTP status a provider error carries, or None (no answer from the server)."""
    if isinstance(exc, openai.APIStatusError | anthropic.APIStatusError):
        return exc.status_code
    if isinstance(exc, ModelTransientError):
        return exc.status
    return None


BUSY = frozenset({408, 409, 429})
"""Client statuses that mean "busy" or "try again", not "this request was refused"."""


def _image_refused(exc: BaseException) -> bool:
    """The server refused the request with the image: a 4xx that is not a busy status.
    A 5xx, a 429 or no answer is the server's trouble, not the image's (review item 2)."""
    status = _status(exc)
    return status is not None and 400 <= status < 500 and status not in BUSY


def _error_label(exc: BaseException) -> str:
    """A harness error's name: the class, with the status when the server answered
    (`ModelTransientError-503`). Never the message."""
    status = _status(exc)
    name = type(exc).__name__
    return name if status is None else f"{name}-{status}"


def _structured_arm(
    arm: Arm,
    message_args: dict[str, Any],
    rules: list[dict[str, Any]],
    image: str,
    provider: ModelProvider,
    sink: Any,
    run_id: str,
) -> dict[str, Any]:
    """`plain` or `pasted`: one structured call with the image."""
    message = plugs.review_message(**message_args, rules=arm_rules(arm, rules), image=image)
    schema: type[BaseModel] = PlainReply if arm == "plain" else ReviewReply
    try:
        reply = models.invoke_structured(
            provider(ROLE, "light"),
            schema,
            [SystemMessage(SYSTEM_PROMPTS[arm]), message],
            seconds=plugs.REVIEW_SECONDS,
            what="reviewer",
            role=ROLE,
            sink=sink,
        )
    except Exception as exc:
        if _image_refused(exc):
            raise HarnessError(run_id, NO_IMAGE) from exc
        raise HarnessError(run_id, _error_label(exc)) from exc
    if isinstance(reply, PlainReply):
        return {
            "findings": [_finding(None, "model", f.what) for f in reply.findings],
            "cited_raw": [],
            "dropped": 0,
            "image": True,
        }
    assert isinstance(reply, ReviewReply)
    return {  # every finding is kept, whatever id it cites
        "findings": [_finding(f.rule_id, "model", f.what) for f in reply.findings],
        "cited_raw": [str(f.rule_id) for f in reply.findings],
        "dropped": 0,
        "image": True,
    }


def _taste_arm(
    message_args: dict[str, Any],
    rules: list[dict[str, Any]],
    screenshot: Path,
    provider: ModelProvider,
    sink: Any,
    run_id: str,
) -> dict[str, Any]:
    """`taste`: the review node's own path, `nodes.review_findings` with the live reviewer."""
    findings, dropped, cited_raw, saw_image = nodes.review_findings(
        rules,
        message_args["workspace"],
        screenshot,
        {
            "run_id": run_id,
            "spec": message_args["spec"],
            "build": message_args["build"],
            "checks": message_args["checks"],
            "round": 0,
            "models": provider,
        },
        [],
        sink,
        plugs.LiveReviewer(),
    )
    if not saw_image:
        raise HarnessError(run_id, NO_IMAGE)
    return {
        "findings": [_finding(f["rule_id"], f.get("source"), f.get("what")) for f in findings],
        "cited_raw": cited_raw,
        "dropped": dropped,
        "image": True,
    }


def call_measures(calls: list[dict[str, Any]]) -> dict[str, Any]:
    """`calls`, tokens, known cost and unknown-cost calls of a run's booked calls."""
    return {
        "calls": len(calls),
        "input_tokens": sum(int(c.get("input_tokens") or 0) for c in calls),
        "output_tokens": sum(int(c.get("output_tokens") or 0) for c in calls),
        "cost_usd": sum(float(c["cost_usd"]) for c in calls if c.get("cost_usd") is not None),
        "unknown_calls": sum(1 for c in calls if c.get("cost_usd") is None),
    }


def _provider(settings: Settings, stored: dict[str, str] | None, ov: "Overrides") -> ModelProvider:
    if ov.models is not None:
        return ov.models
    if settings.mode != "live":
        raise SetRefusedError("evaluation B runs in live mode (or on scripted test models)")
    return LiveModels(settings.env_file, model_local=settings.model_local).for_run(stored)


def _new_run_id(record: Record) -> str:
    from app_factory import runner  # runner imports the graph; only needed here

    return runner.free_run_id(record)


def run_arm(
    settings: Settings, case: Case, arm: Arm, workspace: Path, screenshot: Path,
    *, overrides: Overrides | None = None, rules: list[dict[str, Any]] | None = None,
    checks: dict[str, Any] | None = None,
) -> dict[str, Any]:  # fmt: skip
    """One case run in one arm: a record run in `settings`' data folder (the set's), one
    structured call booked through its sink, the findings. Returns the measured parts of a
    `RUN_KEYS` line; raises `HarnessError` on a harness error (`no-image` included).

    `rules`: the plan-time snapshots of the set's usable rules (default: read from the
    set's rulebook folder). `checks`: the case's fixed checks (default: all passed)."""
    ov = overrides or Overrides()
    clock = ov.clock or time.monotonic
    rules = usable_rules(settings.rulebook_dir) if rules is None else rules
    checks = passed_checks() if checks is None else checks
    message_args = {"spec": dict(case.spec), "build": {}, "checks": checks, "workspace": workspace}
    record = open_record(settings.record_path)
    run_id: str | None = None
    try:
        stored = None
        if settings.mode == "live":
            stored = config.current_model_server(settings)[0].to_dict()
        run_id = _new_run_id(record)
        record.create_run(run_id, f"eval b {case.id} {arm}", Caps(), model_server=stored)
        sink = record.sink(run_id, "review", 0, 0)
        started = clock()
        try:
            provider = _provider(settings, record.model_server(run_id), ov)
            image = plugs.image_url(screenshot)
            if image is None:
                raise HarnessError(run_id, NO_IMAGE)
            if arm == "taste":
                out = _taste_arm(message_args, rules, screenshot, provider, sink, run_id)
            else:
                out = _structured_arm(arm, message_args, rules, image, provider, sink, run_id)
        except (HarnessError, SetRefusedError):
            raise
        except Exception as exc:
            raise HarnessError(run_id, _error_label(exc)) from exc
        out["seconds"] = clock() - started
        out.update(call_measures(record.model_calls(run_id)))
        out.update(run_id=run_id, error=None, error_kind=None)
        return out
    finally:
        record.close()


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


def _server_facts(settings: Settings, ov: Overrides) -> tuple[Any, dict[str, Any]]:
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


def _write_json(path: Path, data: Any) -> None:
    tmp = path.with_name(f".{path.name}.tmp")
    tmp.write_text(json.dumps(data, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    os.replace(tmp, path)


def _append_line(folder: Path, line: dict[str, Any]) -> None:
    with (folder / RUNS_FILE).open("a", encoding="utf-8") as f:
        f.write(json.dumps(line, ensure_ascii=False) + "\n")
        f.flush()
        os.fsync(f.fileno())


def _root(settings: Settings) -> Path:
    return settings.data_dir.joinpath(*EVAL_DIR)


def smoke_passed(settings: Settings, lock: str) -> bool:
    """The latest smoke set on this lock finished with no harness error and no stop."""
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
    if json.loads(summary.read_text(encoding="utf-8")).get("stopped") is not None:
        return False
    lines = read_lines(latest)
    return bool(lines) and not any(ln.get("error_kind") == "harness" for ln in lines)


def _new_set_id(settings: Settings, kind: Kind, lock: str) -> str:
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
    """A smoke: `SMOKE_CASES` in that order (a missing one is refused); a full set: every
    case in file order."""
    if kind == "full":
        return list(cases)
    by_id = {c.id: c for c in cases}
    missing = [i for i in SMOKE_CASES if i not in by_id]
    if missing:
        raise SetRefusedError("smoke case missing: " + ", ".join(missing))
    return [by_id[i] for i in SMOKE_CASES]


def _sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def contained_image(data_dir: Path, rel: Any) -> Path | None:
    """A check's `review_image` as an absolute path, only when it is a file inside the data
    folder after resolving symlinks (as `nodes.review_image`); else None."""
    if not isinstance(rel, str) or not rel:
        return None
    root = data_dir.resolve()
    try:
        path = (root / rel).resolve()
    except (OSError, ValueError):
        return None
    if not path.is_relative_to(root) or not path.is_file():
        return None
    return path


def copy_workspace(dsettings: Settings, case: Case) -> Path:
    """The case's files copied (afresh) to `<set>/data/workspaces/<case>`."""
    target = dsettings.workspaces_dir / case.id
    if target.exists():
        shutil.rmtree(target)
    target.parent.mkdir(parents=True, exist_ok=True)
    shutil.copytree(case.folder, target, symlinks=True)
    return target


def take_screenshot(
    dsettings: Settings, case: Case, workspace: Path, checker: Checker
) -> tuple[Path, dict[str, Any]]:
    """The browser check on the case's workspace copy: its review image (under
    `<set>/data/artifacts/<case>/`) and its fixed checks. A check that fails or gives no
    review image refuses the set (the `<checks>` block must not hint at an answer)."""
    artifacts = dsettings.artifacts_dir / case.id
    artifacts.mkdir(parents=True, exist_ok=True)
    result = checker.check(
        CheckRequest(
            run_id=case.id,
            workspace=workspace,
            round=0,
            artifacts=artifacts,
            data_dir=dsettings.data_dir,
        )
    )
    if result.get("passed") is not True:
        raise SetRefusedError(f"case {case.id}: the browser check did not pass")
    image = contained_image(dsettings.data_dir, result.get("review_image"))
    if image is None:
        raise SetRefusedError(f"case {case.id}: no review image")
    items = [
        {"name": str(i.get("name")), "passed": i.get("passed") is True, "detail": i.get("detail")}
        for i in result.get("items") or []
        if isinstance(i, dict)
    ]
    return image, {"passed": True, "items": items}


def prompt_hash(arm: Arm, case: Case, workspace: Path, checks: dict[str, Any],
                rules: list[dict[str, Any]]) -> str:  # fmt: skip
    """sha256 of the arm's system prompt and the text of its rendered message for `case`
    (the image left out: its bytes may differ between renders)."""
    message = plugs.review_message(
        dict(case.spec), {}, checks, workspace, rules=arm_rules(arm, rules), image=None
    )
    text = f"{SYSTEM_PROMPTS[arm]}\n\n{message.content}"
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def _start_facts(
    settings: Settings, options: SetOptions, lock: str, version: int, chosen: list[Case],
    ov: Overrides,
) -> dict[str, Any]:  # fmt: skip
    commit, clean = _commit()
    models_facts, server = _server_facts(settings, ov)
    kind = options.kind
    return {
        "set_id": _new_set_id(settings, kind, lock),
        "kind": kind,
        "started_at": to_iso(utc_now()),
        "engine_commit": commit,
        "tree_clean": clean,
        "lock": lock,
        "version": version,
        "cases_path": str(options.cases_path),
        "cases": [c.id for c in chosen],
        "models": models_facts,
        "server": server,
        "sampling": SAMPLING,
        "arms": list(ARMS),
        "repeats": 1 if kind == "smoke" else options.repeats,
        "hours": options.hours,
        "rulebook": f"demo @ {(commit or 'unknown')[:8]}",
        "change": options.change or "-",
    }


def summarize_set(folder: Path, facts: dict[str, Any], cases: list[Case],
                  stopped: str | None) -> dict[str, Any]:  # fmt: skip
    """Write `summary.json` and `write-up.md` from the set's facts and `runs.jsonl`."""
    lines = read_lines(folder)
    parts = eval_b_metrics.summarize(
        lines,
        cases,
        list(facts.get("approved") or []),
        dict(facts.get("shown") or {}),
        repeats=int(facts["repeats"]),
    )
    summary = dict(parts)
    summary.update(
        set_id=facts["set_id"], kind=facts["kind"], lock=facts["lock"], arms=list(facts["arms"])
    )
    summary["stopped"] = stopped
    _write_json(folder / SUMMARY_FILE, summary)
    text = eval_b_metrics.write_up({**facts, "stopped": stopped}, summary)
    (folder / WRITE_UP_FILE).write_text(text, encoding="utf-8")
    return summary


def _one_run(
    dsettings: Settings, facts: dict[str, Any], case: Case, arm: Arm, repeat: int,
    ov: Overrides, rules: list[dict[str, Any]],
) -> dict[str, Any]:  # fmt: skip
    """Run one case in one arm and return its line, `RUN_KEYS` exactly (never raises)."""
    line: dict[str, Any] = dict.fromkeys(RUN_KEYS)
    workspace = dsettings.workspaces_dir / case.id
    screenshot = dsettings.data_dir / facts["screenshots"][case.id]["path"]
    try:
        measured = run_arm(
            dsettings, case, arm, workspace, screenshot,
            overrides=ov, rules=rules, checks=facts["checks"][case.id],
        )  # fmt: skip
        line.update({k: v for k, v in measured.items() if k in line})
    except Exception as exc:
        run_id = exc.run_id if isinstance(exc, HarnessError) else None
        line["run_id"] = run_id
        line["error"] = exc.error if isinstance(exc, HarnessError) else type(exc).__name__
        line["error_kind"] = "harness"
        line["findings"], line["cited_raw"], line["dropped"], line["image"] = [], [], 0, False
        if run_id is not None:
            record = open_record(dsettings.record_path)
            try:
                line.update(call_measures(record.model_calls(run_id)))
            finally:
                record.close()
    line.update(
        {"set_id": facts["set_id"], "kind": facts["kind"], "case": case.id, "arm": arm,
         "repeat": repeat}
    )  # fmt: skip
    return {k: line.get(k) for k in RUN_KEYS}


def _prepare(
    dsettings: Settings, facts: dict[str, Any], chosen: list[Case], ov: Overrides, fresh: bool
) -> list[dict[str, Any]]:
    """Seed the set's demo rulebook, copy the workspaces, and on a fresh set take the
    screenshots and fill the facts; on a continued one check the stored screenshots."""
    record = open_record(dsettings.record_path)
    try:
        Rulebook.open(dsettings.rulebook_dir, record)  # the demo rules, seeded fresh
    finally:
        record.close()
    rules = usable_rules(dsettings.rulebook_dir)
    workspaces = {c.id: copy_workspace(dsettings, c) for c in chosen}
    if fresh:
        checker = ov.checker or plugs.live_plugs().checker
        shots: dict[str, Any] = {}
        checks: dict[str, Any] = {}
        for case in chosen:
            image, case_checks = take_screenshot(dsettings, case, workspaces[case.id], checker)
            rel = image.relative_to(dsettings.data_dir.resolve()).as_posix()
            shots[case.id] = {"path": rel, "sha256": _sha256(image)}
            checks[case.id] = case_checks
        facts["screenshots"] = shots
        facts["checks"] = checks
        facts["approved"] = [str(r["id"]) for r in rules if rulebook.is_usable(r)]
        facts["shown"] = shown_ids(rules)
        prompt = next((c for c in chosen if c.id == PROMPT_CASE), None)
        facts["prompt_hash"] = {
            arm: (
                prompt_hash(arm, prompt, workspaces[prompt.id], checks[prompt.id], rules)
                if prompt is not None
                else None
            )
            for arm in ARMS
        }
    else:
        for case in chosen:
            shot = (facts.get("screenshots") or {}).get(case.id)
            path = contained_image(dsettings.data_dir, shot.get("path")) if shot else None
            if path is None or _sha256(path) != shot.get("sha256"):  # type: ignore[union-attr]
                raise SetRefusedError(f"case {case.id}: the screenshot changed or is missing")
    return rules


def run_set(settings: Settings, options: SetOptions, *, overrides: Overrides | None = None) -> Path:
    """Run a set; return its folder (`set.json`, `runs.jsonl`, `summary.json`,
    `write-up.md`, `data/`)."""
    ov = overrides or Overrides()
    clock = ov.clock or time.monotonic
    began = clock()
    if settings.mode != "live" and ov.models is None:
        raise SetRefusedError("evaluation B runs in live mode (or on scripted test models)")
    _check_server(settings, options.spend_stop)
    cases, lock, version = eval_b_cases.load(options.cases_path)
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
        fresh = False
    else:
        if options.kind == "full" and not smoke_passed(settings, lock):
            raise SetRefusedError("run a smoke set on this lock first, with no harness error")
        chosen = choose_cases(cases, options.kind)
        facts = _start_facts(settings, options, lock, version, chosen, ov)
        folder = set_dir(settings, facts["set_id"])
        folder.mkdir(parents=True)
        fresh = True
    dsettings = data_settings(settings, folder / "data")
    # a continued set runs on the server file copied at its start: check that one too
    _check_server(dsettings, options.spend_stop)
    rules = _prepare(dsettings, facts, chosen, ov, fresh)
    if fresh:
        _write_json(folder / SET_FILE, facts)
    # a harness error is tried again on `--continue` (review item 1): only measured runs
    # are done, so the arms end up scored on the same cases
    done = {
        (ln.get("case"), ln.get("arm"), ln.get("repeat"))
        for ln in read_lines(folder)
        if ln.get("error_kind") != "harness"
    }
    stopped: str | None = None
    in_a_row = 0
    for case, arm, repeat in run_order(chosen, ARMS, int(facts["repeats"])):
        if (case.id, arm, repeat) in done:
            continue
        if clock() - began >= options.hours * 3600:
            stopped = "wall-clock"
            break
        if options.spend_stop is not None and _spent(dsettings) >= options.spend_stop:
            stopped = "spend-stop"
            break
        line = _one_run(dsettings, facts, case, arm, repeat, ov, rules)
        _append_line(folder, line)
        in_a_row = in_a_row + 1 if line["error_kind"] == "harness" else 0
        if in_a_row >= HARNESS_ERRORS_IN_A_ROW:
            stopped = "harness-errors"
            break
    summarize_set(folder, facts, chosen, stopped)
    return folder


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


def report(settings: Settings, set_id: str, cases_path: Path) -> dict[str, Any]:
    """Rewrite a set's `summary.json` and `write-up.md` from its `runs.jsonl` (keeping its
    stop reason) and return the summary. The case set must still match the set's lock."""
    folder, facts = _facts(settings, set_id)
    cases, lock, _version = eval_b_cases.load(cases_path)
    if facts.get("lock") != lock:
        raise SetRefusedError("the case set changed since the set started (lock)")
    by_id = {c.id: c for c in cases}
    chosen = [by_id[i] for i in facts.get("cases") or [] if i in by_id]
    old = folder / SUMMARY_FILE
    stopped = json.loads(old.read_text(encoding="utf-8")).get("stopped") if old.is_file() else None
    return summarize_set(folder, facts, chosen, stopped)


def regression_rows(settings: Settings, set_id: str, previous_id: str | None) -> str:
    """The set's rows for the B section of `docs/evals/regression.md`, one per arm,
    against a previous set's summary."""
    folder, facts = _facts(settings, set_id)
    summary = _summary(folder)
    previous = None
    if previous_id is not None:
        previous = _summary(set_dir(settings, previous_id))
    return "\n".join(eval_b_metrics.regression_row(facts, summary, previous, arm) for arm in ARMS)
