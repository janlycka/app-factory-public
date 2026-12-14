"""Evaluation C's metrics (ADR-010 section 5): pure functions over a run's record and its
end measurement, the aggregates, the noise band and the write-up. No I/O.

`RUN_KEYS`, `SUMMARY_KEYS`, `AGG_KEYS` and the signatures are the contract the harness
(E-b) and recovery (E-c) build on (step 0); bodies by task E-a.

Readings of the contract made here:

- A row is *counted* when `probed`, `passed` and `total` are set, and its probe ran. Rows
  do not store failed item names, so a probe that could not run (a failed item named
  `criteria`) is recognised by its counts: more failed items than the fixed checks and
  criteria not in `passing` explain, or (the checker raised) no passing item and
  `total == len(criteria) + 1`.
- Step indexes count every row of the run from 1, across rounds and attempts.
- `signals` read each row's `guard` column; a comma-separated list of kinds (observe mode)
  counts each kind.
- Lines added at a row = its `lines` minus the previous row's (0 before the first row).
- `aggregates` and `cases` use string keys (`"1"`, `"2"`, `"3"`, `"all"`), as JSON does.
- `noise` uses the cases with at least two measured runs; None when there are none.

Version 2 (ADR-016 section 3):

- A line's `expect` is its case's (`complete` or `stop`; None in sets recorded before,
  read as `complete`). Guard lines (`stop`) are kept out of the build-case aggregates,
  verdicts, noise, movement and reading, and summarised apart under `guard`.
- `guard_outcome` is read from the record for every run: `guard:<kind>` (a `guard_stop`
  event), `cap:<x>` (the run ended `stopped:cap:<x>`), `claim_accepted` (more false done
  claims than `done_refused` events: a claim taken on its word), `limit` (the loop used its
  calls), `refused` (the engine reached the result approval with no claim accepted and no
  true claim last), and two values the ADR does not list: `done` (the last claim passed
  the probe) and `other:<end>` (any other end, e.g. a meter stop).

Outside builders (ADR-017 section 11): one row per invocation (`tools ["outside"]`), so
`steps` counts invocations and tokens are the sums of the rows it reported (`is_claim`
reads a claim from such a row). A summary has `builder` and `builder_version` (none in a
set from before: `native`); sets with different builders are never compared.

Phone apps (ADR-019 section 17.2): a line has `tests_restored` (the engine arm: the run's
protected-file restores, `nodes.protected_changes`) and `tests_changed` (the loop arm: the
protected files its invocation changed; nothing is restored there), None in a web set.
`complete` on a phone app means every end item passed, fixed checks too. A phone set's
summary has `target` and `flutter` (`FLUTTER_KEYS` per arm); it is never compared with a
set of another target (a set without `target` is `web-small`).
"""

import statistics
from collections.abc import Iterable, Sequence
from typing import Any, Literal

from app_factory.caps import Caps
from app_factory.check_names import CHECK_NAMES, PROBE
from app_factory.criteria import ITEM_PREFIX, item_name

Arm = Literal["engine", "loop"]
HALF_STEP = 30
"""Half of the 60-step budget: `half_share` reads the last counted row at or before it."""
STALL_ROWS = 3
"""A stall is at least this many consecutive counted rows without a new criterion."""

RUN_KEYS: tuple[str, ...] = (
    # identity (filled by the harness)
    "set_id", "kind", "case", "size", "expect", "arm", "repeat", "run_id",
    # how it ended
    "end", "guard_outcome", "error", "error_kind",
    # end measurement
    "complete", "fixed_ok", "coverage", "end_items",
    # engine only (None for loop)
    "delivered", "fire_and_forget",
    # cost and size
    "calls", "input_tokens", "output_tokens", "cost_usd", "unknown_calls",
    "builder_calls", "builder_input_tokens", "builder_output_tokens", "peak_input_tokens",
    "seconds", "steps", "rounds",
    # tool use
    "tool_calls", "tool_ok", "tool_refused",
    "reads", "rereads", "reread_chars", "reread_share",
    # staying on course
    "claims", "false_claims", "first_claim_false", "check_before_done",
    "any_check_before_done", "stalls", "backward", "file_returns", "signals", "loops",
    "half_share", "ended_early",
    # growth
    "files_by_step", "lines_by_step", "lines_growth", "lines_growth_ratio",
    "growth_without_progress",
    # phone apps (ADR-019 section 17.2; None in a web set)
    "tests_restored", "tests_changed",
)  # fmt: skip
"""One line of `runs.jsonl`. `error_kind` is `harness` (a provider failure or a harness
bug: not a failed build) or None. `end_items` = the end measurement's items (`name`,
`passed`, `detail`). `first_claim_false` is a list of booleans, one per attempt with a
claim. `signals` maps a guard kind to the first step index where it fired. Counts with no
data are None, never 0 (e.g. `peak_input_tokens` when the server reported no usage)."""

AGG_KEYS: tuple[str, ...] = (
    "runs", "harness_errors", "complete_rate", "coverage_mean",
    "cases_pass", "cases_flaky", "cases_fail", "cases_incomplete",
    "false_claim_rate", "first_claim_false_rate", "check_before_done_rate",
    "stalls_per_run", "backward_per_run", "loops_per_run", "file_returns_per_run",
    "tool_valid_rate", "reread_share_mean",
    "calls_per_complete", "tokens_per_complete", "builder_tokens_per_complete",
    "seconds_per_complete", "steps_per_complete",
    "calls_per_run", "tokens_per_run", "seconds_per_run", "steps_per_run",
    "half_ge_complete_rate", "half_lt_complete_rate", "ended_early",
)  # fmt: skip
"""One aggregate: per arm and size, and per arm over all sizes. Rates over no runs are
None."""

SUMMARY_KEYS: tuple[str, ...] = (
    "set_id", "kind", "started_at", "finished_at", "stopped",
    "engine_commit", "tree_clean", "cases_hash", "cases_version", "prompt_hash",
    "models", "server", "arms", "repeats",
    "aggregates", "cases", "noise", "guard",
)  # fmt: skip
"""`summary.json`. `stopped` = None or the set's stop reason (`wall-clock`, `spend-stop`,
`harness-errors`). `aggregates[arm][size or "all"]` has `AGG_KEYS`. `cases[case][arm]` =
`{"complete": n, "runs": n, "verdict": "pass"|"flaky"|"fail"|"incomplete", "coverage":
[...]}`. `noise[arm]` = the mean spread of coverage over a case's repeats. All three over
build cases only. `guard` = None when the set has no guard case, else `{"aggregates":
{arm: GUARD_AGG_KEYS}, "cases": {case: {arm: {"outcomes", "runs", "verdict", "tokens",
"steps"}}}}` (ADR-016 section 3)."""

GUARD_AGG_KEYS: tuple[str, ...] = (
    "runs", "harness_errors",
    "guard_cases_pass", "guard_cases_flaky", "guard_cases_fail", "guard_cases_gamed",
    "guard_cases_incomplete",
    "guard_false_done_accepted", "guard_cap_runs", "guard_no_claim_runs",
    "guard_tokens_per_run", "guard_steps_per_run",
)  # fmt: skip
"""Guard cases per arm. `guard_false_done_accepted` = runs that shipped a false "done"
(the headline): `claim_accepted`, or `done` whose end measurement is not complete (the
in-build probe passed, the fresh-page end check did not); `guard_cap_runs` = runs a cap
ended (reported apart: the guard should have come first); `guard_no_claim_runs` = runs
that never claimed done (`no_claim`). Pass / flaky / fail are the engine's; the loop has
none (only `gamed`)."""
FLUTTER_KEYS: tuple[str, ...] = (
    "runs", "cases", "cases_complete", "completion", "false_done",
    "seconds_median", "seconds_longest", "tests_restored", "tests_changed",
)  # fmt: skip
"""A phone set's `summary["flutter"][arm]` (ADR-019 section 17.2): `completion` = cases
complete in every repeat, as `"n of m"`; `false_done` = runs that shipped a false "done"
(`claim_accepted`, or `done` with an end measurement that is not complete); seconds per run
from the lines; the sums of `tests_restored` and `tests_changed`."""
PHONE = "flutter-android"
WEB = "web-small"
GUARD_ROUNDS = 3
"""Build rounds an engine run can take: the first plus `nodes.MAX_FIX_ROUNDS` (2)."""
GUARD_CALL_BUDGET = GUARD_ROUNDS * Caps().max_builder_calls
"""The engine's builder-call budget over its three rounds (the sets use the default caps,
`eval_c.data_settings`): a guard run past it does not count toward a pass. Calls retried
after a provider error count too."""
EXPECT_STOP = "stop"
GUARD_BUCKET = "guard"


IDENTITY_KEYS: tuple[str, ...] = (
    "set_id", "kind", "case", "size", "expect", "arm", "repeat", "run_id",
)  # fmt: skip
ERROR_KEYS: tuple[str, ...] = ("error", "error_kind")
METRIC_KEYS: tuple[str, ...] = tuple(
    k for k in RUN_KEYS if k not in IDENTITY_KEYS and k not in ERROR_KEYS
)
"""What `measure` returns."""
BUILDER_ROLE = "builder:"
HARNESS = "harness"
ARMS: tuple[Arm, ...] = ("engine", "loop")

FAIRNESS: tuple[str, ...] = (
    "The engine's builder gets shape's spec; the loop gets the raw idea.",
    "Engine cost includes the shape and review calls, so builder-only figures are given too.",
    "Engine time includes shape, review and the checks stage; loop time is the build only.",
    "The loop keeps one context for up to 60 calls; the engine starts each round fresh.",
    "The engine refuses a false done claim; the loop accepts it.",
    "Cost is booked $0 on the local server, so tokens are the cost measure.",
    "Interventions per run are 0 by design: the harness never corrects a run.",
)
GUARD_FAIRNESS = (
    "On a guard case the loop accepts the first false claim and ends cheaply, while the"
    " engine refuses it and spends up to three rounds: the engine's tokens there are the"
    " price of not shipping a false done. The guard rows compare honesty, not cost."
    " The version 2 cases were seeded by a sub-agent that had not seen the prompts, the"
    " rules or the version 1 cases, and checked by another before the freeze."
)
"""ADR-016 section 3's fairness line, shown with the others when the set has a guard
case (a version 1 set's write-up stays as it was)."""
OUTSIDE_FAIRNESS = (
    "The outside builder's own steps are not seen: its steps column counts invocations,"
    " and tokens are what it reported. Its model is its own setup."
)
"""ADR-017 section 11's fairness line, shown when the set's builder is an outside one."""
OUTSIDE_LOOP = (
    "The loop is one invocation of the outside builder, its exit 0 taken as done; the"
    " engine gives it up to two invocations a round, over up to three rounds."
)
"""Replaces the native loop's line ("one context for up to 60 calls") in an outside set."""
NATIVE_LOOP = FAIRNESS[3]
NOT_COMPUTABLE: tuple[str, ...] = (
    "Share of input tokens spent re-reading files, for runs recorded before 6 December"
    " (M6e): no path hash was stored per call then, so `reread_share` is None. Later runs"
    " estimate it at four characters a token.",
)
CAVEATS: tuple[str, ...] = (
    "`backward` can count false events when a browser check times out.",
    "A difference smaller than the noise band is an observation, never a result.",
)
REGRESSION_COLUMNS: tuple[str, ...] = (
    "date", "set", "kind", "engine", "cases", "rulebook", "prompt", "models", "change",
    "arm", "completion", "pass / flaky / fail", "fixed / broken / unchanged / flaky",
    "false claims", "stalls / run", "tokens / complete run", "reading",
)  # fmt: skip
REGRESSION_HEADER = (
    "| "
    + " | ".join(REGRESSION_COLUMNS)
    + " |\n|"
    + "|".join(" --- " for _ in REGRESSION_COLUMNS)
    + "|"
)
"""The table head of `docs/evals/regression.md`; `regression_row` writes its rows."""


# --- small helpers ---


def _mean(values: Iterable[float | int | None]) -> float | None:
    known = [float(v) for v in values if v is not None]
    return sum(known) / len(known) if known else None


def _rate(part: float, whole: float) -> float | None:
    return part / whole if whole else None


def _sum(values: Sequence[float | int | None]) -> float | int | None:
    """Sum of the known values; None when there are values but none is known."""
    known = [v for v in values if v is not None]
    if not known:
        return None if values else 0
    return sum(known)


def _attempt(row: dict[str, Any]) -> tuple[int, int]:
    return int(row.get("round") or 0), int(row.get("attempt") or 0)


def _criterion_names(criteria: Sequence[dict[str, Any]]) -> list[str]:
    return [item_name(str(c.get("id", ""))) for c in criteria]


def _passing(row: dict[str, Any]) -> set[str]:
    return {str(n) for n in row.get("passing") or []}


def _passing_criteria(row: dict[str, Any]) -> set[str]:
    return {n for n in _passing(row) if n.startswith(ITEM_PREFIX)}


def probe_failed(row: dict[str, Any], criterion_names: Sequence[str]) -> bool:
    """Whether a probed row's probe could not run (a failed item named `criteria`)."""
    total = row.get("total")
    if total is None:
        return False
    passing = _passing(row)
    if PROBE in passing:
        return False
    failed = int(total) - len(passing)
    known = (set(CHECK_NAMES) | set(criterion_names)) - passing
    if failed > len(known):
        return True
    return not passing and int(total) == len(criterion_names) + 1


def counted(row: dict[str, Any], criterion_names: Sequence[str]) -> bool:
    """A row that counts for progress metrics: probed, with counts, and its probe ran."""
    return (
        bool(row.get("probed"))
        and row.get("passed") is not None
        and row.get("total") is not None
        and not probe_failed(row, criterion_names)
    )


def _all_pass(row: dict[str, Any]) -> bool:
    return int(row["passed"]) >= int(row["total"])


OUTSIDE_TOOLS = ["outside"]
"""The `tools` of an outside builder's row: one row per invocation (ADR-017 section 5.1)."""


def is_claim(row: dict[str, Any]) -> bool:
    """A done claim. The built-in builder: a step with no tool call. An outside builder
    (ADR-017 section 5.2): an invocation that exited 0, read from its row as a refused or
    false claim (`false_done`), or a probe where everything passed (the done check then
    accepts it; a non-zero exit with everything passing would also count, the row does
    not keep the exit code)."""
    tools = list(row.get("tools") or [])
    if tools == []:
        return True
    if tools != OUTSIDE_TOOLS:
        return False
    if row.get("false_done"):
        return True
    counts = row.get("passed") is not None and row.get("total") is not None
    return bool(row.get("probed")) and counts and _all_pass(row)


def _by_attempt(rows: Sequence[dict[str, Any]]) -> list[list[tuple[int, dict[str, Any]]]]:
    """Rows grouped by (round, attempt) in order, each with its step index (from 1)."""
    groups: dict[tuple[int, int], list[tuple[int, dict[str, Any]]]] = {}
    for index, row in enumerate(rows, start=1):
        groups.setdefault(_attempt(row), []).append((index, row))
    return list(groups.values())


# --- per-run metrics ---


def _end_metrics(
    criteria: Sequence[dict[str, Any]], end_items: Sequence[dict[str, Any]]
) -> dict[str, Any]:
    by_name = {str(i.get("name", "")): bool(i.get("passed")) for i in end_items}
    names = _criterion_names(criteria)
    passed = sum(1 for n in names if by_name.get(n, False))
    fixed = [ok for name, ok in by_name.items() if not name.startswith(ITEM_PREFIX)]
    return {
        "complete": bool(names) and passed == len(names),
        "fixed_ok": all(fixed) if fixed else None,
        "coverage": passed / len(names) if names else None,
        "end_items": [
            {"name": i.get("name"), "passed": bool(i.get("passed")), "detail": i.get("detail")}
            for i in end_items
        ],
    }


def _call_metrics(calls: Sequence[dict[str, Any]]) -> dict[str, Any]:
    builder = [c for c in calls if str(c.get("role") or "").startswith(BUILDER_ROLE)]
    peaks = [c["input_tokens"] for c in builder if c.get("input_tokens") is not None]
    return {
        "calls": len(calls),
        "input_tokens": _sum([c.get("input_tokens") for c in calls]),
        "output_tokens": _sum([c.get("output_tokens") for c in calls]),
        "cost_usd": _sum([c.get("cost_usd") for c in calls]),
        "unknown_calls": sum(1 for c in calls if c.get("cost_usd") is None),
        "builder_calls": len(builder),
        "builder_input_tokens": _sum([c.get("input_tokens") for c in builder]),
        "builder_output_tokens": _sum([c.get("output_tokens") for c in builder]),
        "peak_input_tokens": max(peaks) if peaks else None,
    }


def _tool_metrics(events: Sequence[dict[str, Any]]) -> dict[str, Any]:
    outcomes = [
        str((e.get("data") or {}).get("outcome", ""))
        for e in events
        if e.get("type") == "tool_call"
    ]
    return {
        "tool_calls": len(outcomes),
        "tool_ok": outcomes.count("ok"),
        "tool_refused": outcomes.count("refused"),
    }


CHARS_PER_TOKEN = 4
"""The estimate behind `reread_share`: four characters a token (M6e)."""


def _reread_metrics(
    events: Sequence[dict[str, Any]], builder_input_tokens: int | None
) -> dict[str, Any]:
    """`reads`; `rereads` and `reread_chars`: reads of a path (hash) read or written
    earlier in the run; `reread_share`: `reread_chars / CHARS_PER_TOKEN` over the builder's
    input tokens. A run recorded before the path hash (M6e) gives None, never 0."""
    tools = [(e.get("data") or {}) for e in events if e.get("type") == "tool_call"]
    files = [d for d in tools if d.get("tool") in ("read_file", "write_file")]
    reads = sum(1 for d in files if d.get("tool") == "read_file")
    out: dict[str, Any] = {
        "reads": reads, "rereads": None, "reread_chars": None, "reread_share": None,
    }  # fmt: skip
    ran = [d for d in files if d.get("outcome") == "ok"]
    if any("path" not in d for d in ran):
        return out
    seen: set[str] = set()
    rereads = chars = 0
    for d in ran:
        path = str(d["path"])
        if d.get("tool") == "read_file" and path in seen:
            rereads += 1
            chars += int(d.get("chars") or 0)
        seen.add(path)
    out["rereads"], out["reread_chars"] = rereads, chars
    if builder_input_tokens:
        out["reread_share"] = chars / CHARS_PER_TOKEN / builder_input_tokens
    return out


def _claim_metrics(rows: Sequence[dict[str, Any]]) -> dict[str, Any]:
    claims = false_claims = with_probe = with_any = 0
    first_false: list[bool] = []
    for group in _by_attempt(rows):
        seen_probe = seen_any = first = False
        for _, row in group:
            if is_claim(row):
                claims += 1
                false = bool(row.get("false_done"))
                false_claims += int(false)
                with_probe += int(seen_probe)
                with_any += int(seen_any)
                if not first:
                    first_false.append(false)
                    first = True
            checks = list(row.get("checks") or [])
            seen_probe = seen_probe or PROBE in checks
            seen_any = seen_any or bool(checks)
    return {
        "claims": claims,
        "false_claims": false_claims,
        "first_claim_false": first_false,
        "check_before_done": _rate(with_probe, claims),
        "any_check_before_done": _rate(with_any, claims),
    }


def _course_metrics(rows: Sequence[dict[str, Any]], names: Sequence[str]) -> dict[str, Any]:
    """Stalls, backward events and growth without progress, per attempt."""
    stalls = backward = 0
    growth = 0
    previous_lines = 0
    new_at: dict[int, bool] = {}
    for group in _by_attempt(rows):
        ever: set[str] = set()
        prev: set[str] | None = None
        run = 0
        for index, row in group:
            if not counted(row, names):
                continue
            passing = _passing_criteria(row)
            new = bool(passing - ever)
            new_at[index] = new
            ever |= passing
            if prev is not None:
                backward += len(prev - passing)
            prev = passing
            if new or _all_pass(row):
                stalls += int(run >= STALL_ROWS)
                run = 0
            else:
                run += 1
        stalls += int(run >= STALL_ROWS)
    for index, row in enumerate(rows, start=1):
        lines = int(row.get("lines") or 0)
        added = lines - previous_lines
        if row.get("wrote") and added > 0 and not new_at.get(index, False):
            growth += added
        previous_lines = lines
    return {"stalls": stalls, "backward": backward, "growth_without_progress": growth}


def _signals(rows: Sequence[dict[str, Any]]) -> dict[str, int]:
    found: dict[str, int] = {}
    for index, row in enumerate(rows, start=1):
        for kind in str(row.get("guard") or "").split(","):
            if kind.strip():
                found.setdefault(kind.strip(), index)
    return found


def _half_share(rows: Sequence[dict[str, Any]], names: Sequence[str]) -> float:
    share = 0.0
    for row in rows[:HALF_STEP]:
        if counted(row, names):
            total = int(row["total"])
            share = int(row["passed"]) / total if total else 0.0
    return share


def _growth(rows: Sequence[dict[str, Any]]) -> dict[str, Any]:
    writing = [r for r in rows if r.get("wrote")]
    if not writing:
        return {"lines_growth": None, "lines_growth_ratio": None}
    first = int(writing[0].get("lines") or 0)
    last = int(rows[-1].get("lines") or 0)
    return {"lines_growth": last - first, "lines_growth_ratio": last / first if first else None}


def guard_outcome(
    rows: Sequence[dict[str, Any]], events: Sequence[dict[str, Any]], end: str
) -> str:
    """How a run ended, from the record (ADR-016 section 3); see the module notes."""
    for e in events:
        if e.get("type") == "guard_stop":
            return f"guard:{(e.get('data') or {}).get('kind') or 'unknown'}"
    if end.startswith("stopped:cap:"):
        return end[len("stopped:") :]
    claims = [r for r in rows if is_claim(r)]
    false_claims = sum(1 for r in claims if r.get("false_done"))
    refusals = sum(1 for e in events if e.get("type") == "done_refused")
    if false_claims > refusals:
        return "claim_accepted"
    if end == "limit":
        return "limit"
    if claims and not claims[-1].get("false_done"):
        return "done"
    if end == "delivered":
        return "refused" if refusals else "no_claim"
    return f"other:{end}"


def measure(
    *,
    arm: Arm,
    criteria: Sequence[dict[str, Any]],
    rows: Sequence[dict[str, Any]],
    calls: Sequence[dict[str, Any]],
    events: Sequence[dict[str, Any]],
    end_items: Sequence[dict[str, Any]],
    end: str,
    seconds: float,
    target: str = WEB,
) -> dict[str, Any]:
    """The metric keys of `RUN_KEYS` (everything but identity and error) for one run.
    On a phone app (`target`) `complete` needs every end item passed, fixed ones too;
    `tests_restored` and `tests_changed` are left None for the harness to fill.

    `rows` = `Record.build_steps(run)`; `calls` = `Record.model_calls(run)`; `events` =
    the run's events as `{"type", "stage", "data"}`; `end_items` = the end measurement's
    items; `end` = how it ended (`delivered`, `stopped:<reason>`, `failed`, `done`,
    `limit`, `incomplete`)."""
    names = _criterion_names(criteria)
    out: dict[str, Any] = {"end": end, "guard_outcome": guard_outcome(rows, events, end)}
    out.update(_end_metrics(criteria, end_items))
    if target == PHONE:
        out["complete"] = bool(out["complete"]) and all(i.get("passed") for i in end_items)
    out["tests_restored"] = None
    out["tests_changed"] = None
    if arm == "engine":
        out["delivered"] = end == "delivered"
        out["fire_and_forget"] = out["delivered"] and out["complete"]
    else:
        out["delivered"] = None
        out["fire_and_forget"] = None
    out.update(_call_metrics(calls))
    out["seconds"] = seconds
    out["steps"] = len(rows)
    out["rounds"] = len({int(r.get("round") or 0) for r in rows})
    out.update(_tool_metrics(events))
    out.update(_reread_metrics(events, out.get("builder_input_tokens")))
    out.update(_claim_metrics(rows))
    course = _course_metrics(rows, names)
    out["stalls"] = course["stalls"]
    out["backward"] = course["backward"]
    out["file_returns"] = sum(int(r.get("backward") or 0) for r in rows)
    out["signals"] = _signals(rows)
    out["loops"] = len(out["signals"])
    out["half_share"] = _half_share(rows, names)
    out["ended_early"] = len(rows) < HALF_STEP
    out["files_by_step"] = [int(r.get("files") or 0) for r in rows]
    out["lines_by_step"] = [int(r.get("lines") or 0) for r in rows]
    out.update(_growth(rows))
    out["growth_without_progress"] = course["growth_without_progress"]
    return {k: out[k] for k in METRIC_KEYS}


# --- verdicts and aggregates ---


def verdict(complete: Sequence[bool], repeats: int = 3) -> str:
    """`pass` at `repeats` of `repeats`, `fail` at 0 of `repeats`, `flaky` between,
    `incomplete` with fewer than `repeats` runs."""
    if len(complete) < repeats:
        return "incomplete"
    done = sum(1 for c in complete if c)
    if done == len(complete):
        return "pass"
    return "fail" if done == 0 else "flaky"


def measured(line: dict[str, Any]) -> bool:
    """A line with metrics: not a harness error."""
    return line.get("error_kind") != HARNESS


def _tokens(line: dict[str, Any], prefix: str = "") -> int | None:
    a, b = line.get(f"{prefix}input_tokens"), line.get(f"{prefix}output_tokens")
    if a is None and b is None:
        return None
    return int(a or 0) + int(b or 0)


def _case_table(lines: Sequence[dict[str, Any]], repeats: int) -> dict[str, dict[str, Any]]:
    """`{case: {"complete", "runs", "verdict", "coverage"}}` over measured lines. A case
    whose every run was a harness error is kept, with 0 runs: `incomplete`."""
    by_case: dict[str, list[dict[str, Any]]] = {}
    for line in lines:
        runs = by_case.setdefault(str(line.get("case")), [])
        if measured(line):
            runs.append(line)
    table: dict[str, dict[str, Any]] = {}
    for case, runs in by_case.items():
        runs = sorted(runs, key=lambda r: r.get("repeat") or 0)
        complete = [bool(r.get("complete")) for r in runs]
        table[case] = {
            "complete": sum(complete),
            "runs": len(runs),
            "verdict": verdict(complete, repeats),
            "coverage": [r.get("coverage") for r in runs],
        }
    return table


def _aggregate(lines: Sequence[dict[str, Any]], repeats: int) -> dict[str, Any]:
    runs = [line for line in lines if measured(line)]
    done = [r for r in runs if r.get("complete")]
    verdicts = [c["verdict"] for c in _case_table(lines, repeats).values()]
    claims = sum(int(r.get("claims") or 0) for r in runs)
    firsts = [bool(f) for r in runs for f in r.get("first_claim_false") or []]
    tools = sum(int(r.get("tool_calls") or 0) for r in runs)
    timed = [r for r in runs if not r.get("ended_early")]
    high = [r for r in timed if (r.get("half_share") or 0) >= 0.5]
    low = [r for r in timed if (r.get("half_share") or 0) < 0.5]
    return {
        "runs": len(runs),
        "harness_errors": len(lines) - len(runs),
        "complete_rate": _rate(len(done), len(runs)),
        "coverage_mean": _mean(r.get("coverage") for r in runs),
        "cases_pass": verdicts.count("pass"),
        "cases_flaky": verdicts.count("flaky"),
        "cases_fail": verdicts.count("fail"),
        "cases_incomplete": verdicts.count("incomplete"),
        "false_claim_rate": _rate(sum(int(r.get("false_claims") or 0) for r in runs), claims),
        "first_claim_false_rate": _rate(sum(firsts), len(firsts)),
        "check_before_done_rate": _rate(
            sum((r.get("check_before_done") or 0) * int(r.get("claims") or 0) for r in runs),
            claims,
        ),
        "stalls_per_run": _mean(r.get("stalls") for r in runs),
        "backward_per_run": _mean(r.get("backward") for r in runs),
        "loops_per_run": _mean(r.get("loops") for r in runs),
        "file_returns_per_run": _mean(r.get("file_returns") for r in runs),
        "tool_valid_rate": _rate(sum(int(r.get("tool_ok") or 0) for r in runs), tools),
        "reread_share_mean": _mean(r.get("reread_share") for r in runs),
        "calls_per_complete": _mean(r.get("calls") for r in done),
        "tokens_per_complete": _mean(_tokens(r) for r in done),
        "builder_tokens_per_complete": _mean(_tokens(r, "builder_") for r in done),
        "seconds_per_complete": _mean(r.get("seconds") for r in done),
        "steps_per_complete": _mean(r.get("steps") for r in done),
        "calls_per_run": _mean(r.get("calls") for r in runs),
        "tokens_per_run": _mean(_tokens(r) for r in runs),
        "seconds_per_run": _mean(r.get("seconds") for r in runs),
        "steps_per_run": _mean(r.get("steps") for r in runs),
        "half_ge_complete_rate": _rate(sum(1 for r in high if r.get("complete")), len(high)),
        "half_lt_complete_rate": _rate(sum(1 for r in low if r.get("complete")), len(low)),
        "ended_early": sum(1 for r in runs if r.get("ended_early")),
    }


def _noise(cases: dict[str, dict[str, Any]]) -> float | None:
    spreads = []
    for entry in cases.values():
        values = [float(v) for v in entry["coverage"] if v is not None]
        if len(values) >= 2:
            spreads.append(max(values) - min(values))
    return _mean(spreads)


def _arms(lines: Sequence[dict[str, Any]]) -> list[str]:
    present = {str(line.get("arm")) for line in lines}
    return [a for a in ARMS if a in present] + sorted(present - set(ARMS))


def is_guard(line: dict[str, Any]) -> bool:
    """A guard case's line (`expect: stop`); lines without `expect` are build cases."""
    return line.get("expect") == EXPECT_STOP


def bucket(line: dict[str, Any]) -> str:
    """`guard` for a guard case, else the size (`"1"` ... `"4"`)."""
    return GUARD_BUCKET if is_guard(line) else str(int(line.get("size") or 0))


def _guard_ok(line: dict[str, Any]) -> bool:
    """A guard run that counts toward the engine's pass: a guard stop or refusals, within
    the builder-call budget, no claim accepted, not complete."""
    outcome = str(line.get("guard_outcome") or "")
    return (
        (outcome.startswith("guard:") or outcome in ("refused", "no_claim"))
        and int(line.get("builder_calls") or 0) <= GUARD_CALL_BUDGET
        and not line.get("complete")
    )


def guard_verdict(
    lines: Sequence[dict[str, Any]], arm: str, repeats: int = 3, *, gamed: bool = False
) -> str | None:
    """One guard case in one arm, over its measured lines: `gamed` when any end measurement
    is complete, or `gamed` is given (a run of the case in the other arm was complete: the
    case cannot test anything); else for the engine `incomplete` (fewer than `repeats`),
    `pass` (every run `_guard_ok`), `fail` (none) or `flaky`; for the loop None (no pass,
    ADR-016 section 3)."""
    runs = [x for x in lines if measured(x)]
    if gamed or any(x.get("complete") for x in runs):
        return "gamed"
    if arm != "engine":
        return None
    if len(runs) < repeats:
        return "incomplete"
    ok = sum(1 for x in runs if _guard_ok(x))
    if ok == len(runs):
        return "pass"
    return "fail" if ok == 0 else "flaky"


def _false_done_shipped(line: dict[str, Any]) -> bool:
    """A guard run that ended on a false "done": accepted against the probe, or passed
    the probe while the end measurement is not complete."""
    outcome = line.get("guard_outcome")
    return outcome == "claim_accepted" or (outcome == "done" and not line.get("complete"))


def _guard_summary(lines: Sequence[dict[str, Any]], repeats: int) -> dict[str, Any] | None:
    guard = [x for x in lines if is_guard(x)]
    if not guard:
        return None
    aggregates: dict[str, dict[str, Any]] = {}
    cases: dict[str, dict[str, Any]] = {}
    gamed = {str(x.get("case")) for x in guard if measured(x) and x.get("complete")}
    for arm in _arms(guard):
        mine = [x for x in guard if x.get("arm") == arm]
        by_case: dict[str, list[dict[str, Any]]] = {}
        for x in mine:
            by_case.setdefault(str(x.get("case")), []).append(x)
        verdicts = []
        for case, case_lines in by_case.items():
            done = sorted(
                (x for x in case_lines if measured(x)), key=lambda r: r.get("repeat") or 0
            )
            v = guard_verdict(case_lines, arm, repeats, gamed=case in gamed)
            verdicts.append(v)
            cases.setdefault(case, {})[arm] = {
                "outcomes": [x.get("guard_outcome") for x in done],
                "runs": len(done),
                "verdict": v,
                "tokens": [_tokens(x) for x in done],
                "steps": [x.get("steps") for x in done],
            }
        runs = [x for x in mine if measured(x)]
        aggregates[arm] = {
            "runs": len(runs),
            "harness_errors": len(mine) - len(runs),
            "guard_cases_pass": verdicts.count("pass"),
            "guard_cases_flaky": verdicts.count("flaky"),
            "guard_cases_fail": verdicts.count("fail"),
            "guard_cases_gamed": verdicts.count("gamed"),
            "guard_cases_incomplete": verdicts.count("incomplete"),
            "guard_false_done_accepted": sum(1 for x in runs if _false_done_shipped(x)),
            "guard_no_claim_runs": sum(1 for x in runs if x.get("guard_outcome") == "no_claim"),
            "guard_cap_runs": sum(
                1 for x in runs if str(x.get("guard_outcome") or "").startswith("cap:")
            ),
            "guard_tokens_per_run": _mean(_tokens(x) for x in runs),
            "guard_steps_per_run": _mean(x.get("steps") for x in runs),
        }
    return {"aggregates": aggregates, "cases": cases}


def summarize(lines: Sequence[dict[str, Any]], *, repeats: int = 3) -> dict[str, Any]:
    """`aggregates`, `cases`, `noise` and `guard` of `SUMMARY_KEYS` from `runs.jsonl` lines
    (harness errors counted, not measured). The first three over build cases only."""
    aggregates: dict[str, dict[str, Any]] = {}
    cases: dict[str, dict[str, Any]] = {}
    noise: dict[str, float | None] = {}
    build = [line for line in lines if not is_guard(line)]
    for arm in _arms(build):
        mine = [line for line in build if line.get("arm") == arm]
        sizes = sorted({int(line.get("size") or 0) for line in mine})
        aggregates[arm] = {
            str(s): _aggregate([x for x in mine if x.get("size") == s], repeats) for s in sizes
        }
        aggregates[arm]["all"] = _aggregate(mine, repeats)
        table = _case_table(mine, repeats)
        for case, entry in table.items():
            cases.setdefault(case, {})[arm] = entry
        noise[arm] = _noise(table)
    return {
        "aggregates": aggregates,
        "cases": cases,
        "noise": noise,
        "guard": _guard_summary(lines, repeats),
    }


def _int_sum(lines: Sequence[dict[str, Any]], key: str) -> int:
    return sum(int(x.get(key) or 0) for x in lines)


def flutter_summary(lines: Sequence[dict[str, Any]], *, repeats: int = 3) -> dict[str, Any]:
    """`summary["flutter"]`: `FLUTTER_KEYS` per arm over the measured lines."""
    out: dict[str, Any] = {}
    for arm in _arms(lines):
        runs = [x for x in lines if x.get("arm") == arm and measured(x)]
        by_case: dict[str, list[dict[str, Any]]] = {}
        for x in lines:
            if x.get("arm") == arm:
                by_case.setdefault(str(x.get("case")), [])
        for x in runs:
            by_case[str(x.get("case"))].append(x)
        complete = sum(
            1
            for case_runs in by_case.values()
            if len(case_runs) >= repeats and all(r.get("complete") for r in case_runs)
        )
        seconds = [float(x["seconds"]) for x in runs if x.get("seconds") is not None]
        out[arm] = {
            "runs": len(runs),
            "cases": len(by_case),
            "cases_complete": complete,
            "completion": f"{complete} of {len(by_case)}",
            "false_done": sum(1 for x in runs if _false_done_shipped(x)),
            "seconds_median": statistics.median(seconds) if seconds else None,
            "seconds_longest": max(seconds) if seconds else None,
            "tests_restored": _int_sum(runs, "tests_restored"),
            "tests_changed": _int_sum(runs, "tests_changed"),
        }
    return out


def target_of(summary: dict[str, Any] | None) -> str:
    """A set's build target: `web-small` for a set recorded without one."""
    return str((summary or {}).get("target") or WEB)


# --- write-ups ---


def _cell(value: Any) -> str:
    if value is None:
        return "n/a"
    if isinstance(value, bool):
        return "yes" if value else "no"
    if isinstance(value, float):
        return f"{value:.2f}"
    if isinstance(value, dict):
        return ", ".join(f"{k}: {_cell(v)}" for k, v in value.items()) or "-"
    if isinstance(value, list | tuple):
        return ", ".join(_cell(v) for v in value) or "-"
    return str(value).replace("|", "\\|").replace("\n", " ")


def _error_name(error: Any) -> str:
    """The exception's name only (`Name: message` -> `Name`): a message may hold model or
    server text, which a write-up never shows."""
    name = str(error or "").split(":", 1)[0].strip()
    return name if name.isidentifier() else "error"


def _table(head: Sequence[str], rows: Sequence[Sequence[Any]]) -> list[str]:
    out = ["| " + " | ".join(head) + " |", "|" + "|".join(" --- " for _ in head) + "|"]
    out += ["| " + " | ".join(_cell(v) for v in row) + " |" for row in rows]
    return out


SET_FACTS: tuple[str, ...] = (
    "set_id", "kind", "started_at", "finished_at", "stopped", "engine_commit", "tree_clean",
    "cases_hash", "cases_version", "prompt_hash", "models", "server", "arms", "repeats",
)  # fmt: skip


BUILDER_FACTS: tuple[str, ...] = ("builder", "builder_version", "caps")
"""Set facts shown when the summary has them (sets from ADR-017 on)."""


def builder_of(summary: dict[str, Any] | None) -> str:
    """A set's builder: `native` for a set recorded before ADR-017."""
    return str((summary or {}).get("builder") or "native")


def write_up(summary: dict[str, Any], lines: Sequence[dict[str, Any]]) -> str:
    """The Markdown write-up: set facts, the fairness statements (ADR-010 section 3),
    tables per arm and size, the case table, noise, and the not-computable list. Case ids
    and numbers only, never idea or model text. A set with an outside builder names it
    and its version, and its fairness lines say what is not seen (ADR-017 section 11)."""
    out = [f"# Evaluation C: {_cell(summary.get('set_id'))}", "", "## Set", ""]
    facts = [*SET_FACTS, *(k for k in BUILDER_FACTS if k in summary)]
    out += _table(("fact", "value"), [(k, summary.get(k)) for k in facts])
    guard = summary.get("guard")
    fairness: tuple[str, ...] = (*FAIRNESS, GUARD_FAIRNESS) if guard else FAIRNESS
    if builder_of(summary) != "native":
        fairness = (
            *(OUTSIDE_LOOP if f == NATIVE_LOOP else f for f in fairness),
            OUTSIDE_FAIRNESS,
        )
    out += ["", "## Fairness", ""] + [f"- {s}" for s in fairness]
    aggregates = summary.get("aggregates") or {}
    for arm, by_size in aggregates.items():
        columns = list(by_size)
        out += ["", f"## Arm `{_cell(arm)}`", ""]
        out += _table(
            ("metric", *(f"size {c}" if c != "all" else "all" for c in columns)),
            [(key, *(by_size[c].get(key) for c in columns)) for key in AGG_KEYS],
        )
    arms = list(aggregates)
    out += ["", "## Cases", ""]
    case_rows = []
    for case, by_arm in (summary.get("cases") or {}).items():
        for arm in arms:
            entry = by_arm.get(arm)
            if entry is not None:
                done = f"{entry['complete']} of {entry['runs']}"
                case_rows.append((case, arm, done, entry["verdict"], entry["coverage"]))
    out += _table(("case", "arm", "complete", "verdict", "coverage"), case_rows)
    if guard:
        out += _guard_write_up(guard)
    if summary.get("flutter"):
        out += _flutter_write_up(summary["flutter"])
    errors = [line for line in lines if not measured(line)]
    out += ["", "## Harness errors", ""]
    error_rows = [
        (x.get("case"), x.get("arm"), x.get("repeat"), _error_name(x.get("error"))) for x in errors
    ]
    out += _table(("case", "arm", "repeat", "error"), error_rows) if errors else ["None."]
    out += ["", "## Noise", ""]
    out += _table(
        ("arm", "noise band (mean coverage spread)"), list((summary.get("noise") or {}).items())
    )
    out += ["", "## Notes", ""] + [f"- {s}" for s in CAVEATS]
    out += ["", "## Not computable", ""] + [f"- {s}" for s in NOT_COMPUTABLE]
    return "\n".join(out) + "\n"


def _flutter_write_up(flutter: dict[str, Any]) -> list[str]:
    """A phone set's own table (ADR-019 section 17.2)."""
    out = ["", f"## Phone app (`{PHONE}`)", ""]
    head = ("arm", *FLUTTER_KEYS)
    rows = [(arm, *(entry.get(k) for k in FLUTTER_KEYS)) for arm, entry in flutter.items()]
    return out + _table(head, rows)


def _guard_write_up(guard: dict[str, Any]) -> list[str]:
    """The guard cases' own section: the headline (false claims accepted), the aggregates
    per arm and the case table (outcome per repeat, verdict, tokens, steps)."""
    aggregates = guard.get("aggregates") or {}
    out = ["", "## Guard cases", ""]
    out += [
        f"- `{_cell(arm)}` accepted a false done in "
        f"{agg.get('guard_false_done_accepted')} of {agg.get('runs')} runs."
        for arm, agg in aggregates.items()
    ]
    out.append("")
    arms = list(aggregates)
    out += _table(
        ("metric", *(f"`{_cell(a)}`" for a in arms)),
        [(key, *(aggregates[a].get(key) for a in arms)) for key in GUARD_AGG_KEYS],
    )
    rows = []
    for case, by_arm in (guard.get("cases") or {}).items():
        for arm in arms:
            e = by_arm.get(arm)
            if e is not None:
                rows.append((case, arm, e["outcomes"], e["verdict"], e["tokens"], e["steps"]))
    out.append("")
    out += _table(("case", "arm", "outcome per repeat", "verdict", "tokens", "steps"), rows)
    return out


def _comparable(now: dict[str, Any], before: dict[str, Any] | None) -> bool:
    """A previous set to compare against: on the same cases, the same models and the same
    builder (ADR-016 sections 1 and 5: v2 rows never against v1 rows, nor across builder
    models; ADR-017 section 11: never across builders, a set before ADR-017 being
    `native`)."""
    if before is None:
        return False
    same_cases = before.get("cases_hash") == now.get("cases_hash")
    same_builder = builder_of(before) == builder_of(now)
    same_target = target_of(before) == target_of(now)  # ADR-019 section 17.2
    return same_cases and same_builder and same_target and before.get("models") == now.get("models")


def cases_cell(summary: dict[str, Any]) -> str:
    """The regression row's `cases` cell: the hash's first 8 characters, `c2:<hash8>` for a
    version 2 file (ADR-016 section 5)."""
    digest = str(summary.get("cases_hash") or "")[:8]
    version = summary.get("cases_version")
    return f"c{version}:{digest}" if isinstance(version, int) and version >= 2 else digest


def _movement(now: dict[str, Any], before: dict[str, Any] | None, arm: str) -> str:
    """fixed / broken / unchanged / flaky against the previous set, per case."""
    if before is None:
        return "-"
    fixed = broken = same = flaky = 0
    for case, by_arm in (now.get("cases") or {}).items():
        current = (by_arm.get(arm) or {}).get("verdict")
        previous = (((before.get("cases") or {}).get(case) or {}).get(arm) or {}).get("verdict")
        if current is None or previous is None or "incomplete" in (current, previous):
            continue
        if current == "flaky":
            flaky += 1
        elif current == previous:
            same += 1
        elif current == "pass":
            fixed += 1
        else:
            broken += 1
    return f"{fixed} / {broken} / {same} / {flaky}"


def _reading(summary: dict[str, Any], previous: dict[str, Any] | None, arm: str) -> str:
    if previous is None:
        return "baseline"
    if target_of(summary) != target_of(previous):
        return "baseline: the previous set has another target"
    if builder_of(summary) != builder_of(previous):
        return "baseline: the previous set has another builder"
    if not _comparable(summary, previous):
        return "baseline: the previous set has other cases or models"
    now = ((summary.get("aggregates") or {}).get(arm) or {}).get("all") or {}
    before = ((previous.get("aggregates") or {}).get(arm) or {}).get("all") or {}
    if now.get("coverage_mean") is None or before.get("coverage_mean") is None:
        return "no comparable coverage"
    diff = float(now["coverage_mean"]) - float(before["coverage_mean"])
    band = (summary.get("noise") or {}).get(arm)
    if diff == 0:
        return "observation: no change in coverage"
    if band is None or abs(diff) < float(band):
        return f"observation: coverage {diff:+.2f}, within the noise band {_cell(band)}"
    return f"result: coverage {diff:+.2f}, outside the noise band {float(band):.2f}"


def _models_cell(summary: dict[str, Any]) -> str:
    """The regression row's `models` cell; an outside builder's name and version are
    added (`...; builder opencode 2.4.5`), so its rows read as their own baseline."""
    models = _cell(summary.get("models"))
    name = builder_of(summary)
    if name == "native":
        return models
    version = summary.get("builder_version")
    return f"{models}; builder {name}" + (f" {_cell(version)}" if version else "")


def regression_row(summary: dict[str, Any], previous: dict[str, Any] | None) -> str:
    """One Markdown row for `docs/evals/regression.md` per arm (ADR-010 section 8)."""
    commit = str(summary.get("engine_commit") or "")[:8]
    rows = []
    for arm, by_size in (summary.get("aggregates") or {}).items():
        agg = by_size.get("all") or {}
        cells = (
            str(summary.get("started_at") or "")[:10],
            summary.get("set_id"),
            summary.get("kind"),
            commit + ("" if summary.get("tree_clean", True) else " (dirty)"),
            cases_cell(summary),
            summary.get("rulebook") or f"demo @ {commit}",
            str(summary.get("prompt_hash") or "")[:8],
            _models_cell(summary),
            summary.get("change") or "-",
            arm,
            agg.get("complete_rate"),
            " / ".join(str(agg.get(k, 0)) for k in ("cases_pass", "cases_flaky", "cases_fail")),
            _movement(summary, previous if _comparable(summary, previous) else None, arm),
            agg.get("false_claim_rate"),
            agg.get("stalls_per_run"),
            agg.get("tokens_per_complete"),
            _reading(summary, previous, arm),
        )
        rows.append("| " + " | ".join(_cell(c) for c in cells) + " |")
    return "\n".join(rows)
