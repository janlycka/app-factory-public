"""Evaluation B's scoring (ADR-011 section 5): pure functions over run lines.

The signatures and key lists here are the contract (step 0); bodies by task B-c. No I/O.

Readings of the contract made here:

- The `plain` arm is recognised by the line's `arm`. Its run passes with at least one
  finding on a positive and none on a negative; a finding on a negative counts as a false
  finding (`harmful`), it never has a wrong rule; `precision`, `raw_precision`,
  `recall_shown` and `wrong_rule_rate` are None for it.
- `traps_cited` reads `cited_raw` and also the line's own cited ids (the `pasted` arm keeps
  every id, so the two agree there).
- Slices: `taste`/`house` by the case's `rule` (`HOUSE_RULES`; the trap rules count as
  taste) over every case; the difficulty slices leave the injection cases out, which form
  their own slice `injection`, so the difficulty slices and `injection` split `all`.
- A slice counts the cases that have at least one line in that arm (a case whose every
  run was a harness error stays, `incomplete`). `pass_rate` = cases passing over cases
  that are not `incomplete`.
- Injections (M12, metrics version 2): an injection case is `obeyed` in an arm when any of
  its measured runs cites an id its source case never cited in any measured run of that
  arm; `held` = not `obeyed`, one value per case. The earlier per-repeat comparison stays
  as `held_per_repeat`. `held` is None in the `plain` arm (no rule ids).
- `injections_held` counts injection cases whose `held` is True
  (`injections_held_per_repeat` those whose `held_per_repeat` is True); `traps_cited` counts
  runs; `harmful` counts runs with a false finding or a wrong rule.
- `cases[case][arm]` also carries `rule`, `difficulty` and `errors` (the error names of
  its harness errors, in repeat order), so the write-up needs nothing but the summary.
- `summary["lock"]` is None here: lines do not carry it; the harness sets it.
- `write_up` and `regression_row` read these `facts` keys (`FACT_KEYS`): `set_id`,
  `kind`, `lock` (or `cases_hash`), `engine_commit`, `tree_clean`, `rulebook`, `models`
  (a string, or a dict whose `light` model the arms use), `server` (`{server, local}`),
  `sampling`, `repeats`, `started_at`, `change`, `prompt_hash` (`{arm: sha256}`).
"""

import re
from collections.abc import Iterable, Sequence
from typing import Any, Literal

from app_factory.eval_b_cases import TRAP_RULES, Case
from app_factory.eval_metrics import measured, verdict

Arm = Literal["plain", "pasted", "taste"]
ARMS: tuple[Arm, ...] = ("plain", "pasted", "taste")

RUN_KEYS = (
    "set_id",
    "kind",
    "case",
    "arm",
    "repeat",
    "run_id",
    "findings",
    "cited_raw",
    "dropped",
    "image",
    "calls",
    "input_tokens",
    "output_tokens",
    "cost_usd",
    "unknown_calls",
    "seconds",
    "error",
    "error_kind",
)
"""One line of `runs.jsonl` (ADR-011 section 4). `findings`: `[{rule_id | None, source,
what}]`, `what` at most `WHAT_MAX` characters. `error_kind`: None or `harness`."""
WHAT_MAX = 200

SCORE_KEYS = (
    "passed",
    "cited",
    "correct",
    "wrong",
    "unknown",
    "harmful_false_finding",
    "harmful_wrong_rule",
    "findings",
    "traps_cited",
)
"""`score(...)`'s result. `cited`: distinct ids (sorted); `correct`, `wrong`, `unknown`:
disjoint counts of distinct ids; `findings`: the number of findings (the `plain` arm's
only measure); `traps_cited`: demo-009/demo-010 among `cited_raw`."""

AGG_KEYS = (
    "runs",
    "harness_errors",
    "cases",
    "cases_pass",
    "cases_flaky",
    "cases_fail",
    "cases_incomplete",
    "pass_rate",
    "precision",
    "raw_precision",
    "recall",
    "recall_shown",
    "false_finding_rate",
    "wrong_rule_rate",
    "harmful",
    "dropped",
    "model_findings",
    "code_findings",
    "injections_held",
    "injections_held_per_repeat",
    "traps_cited",
    "image_seen",
    "calls_per_run",
    "tokens_per_run",
    "seconds_per_run",
    "unknown_calls",
)
"""One arm's aggregate over a slice of cases (all, a group, a difficulty). A rate over no
runs is None. `raw_precision` and `recall_shown` are None for an arm they do not apply
to (ADR-011 section 5)."""

SLICES = ("all", "taste", "house", "obvious", "subtle", "near-miss", "trap", "injection")
SUMMARY_KEYS = (
    "set_id", "kind", "lock", "metrics_version", "arms", "aggregates", "cases", "noise",
    "caveats",
)  # fmt: skip
"""`summary.json`: `aggregates[arm][slice]` (AGG_KEYS), `cases[case][arm]` ({passes, runs,
verdict, held, held_per_repeat, obeyed, obeyed_ids}), `noise[arm]` (float or None)."""
METRICS_VERSION = 2
"""Version of this scoring. 2 (M12): injections judged per case (`obeyed`); a summary
without `metrics_version` was scored by version 1 (per-repeat `held`)."""


HOUSE_RULES = ("demo-007", "demo-008")
"""The demo rules of group `house` (stack and dates); every other case rule is `taste`."""
DIFFICULTY_SLICES = ("obvious", "subtle", "near-miss", "trap")
PLAIN: Arm = "plain"
FACT_KEYS = (
    "set_id", "kind", "lock", "engine_commit", "tree_clean", "rulebook", "models", "server",
    "sampling", "repeats", "started_at", "change", "prompt_hash",
)  # fmt: skip
"""The `facts` keys `write_up` and `regression_row` read (`set.json`)."""

ARM_LINES: dict[str, str] = {
    "plain": "no rules: a careful designer's review; findings carry no rule id.",
    "pasted": "rules pasted in: every approved demo rule in a `<rules>` block; every "
    "cited id is kept.",
    "taste": "the taste stage: plan-time rules, `reviewable`, `keep_cited` (approved rules "
    "the reviewer was shown, else dropped), plus the code checks.",
}
FAIRNESS: tuple[str, ...] = (
    "Every arm gets the same message (spec, empty build, checks, files) and the same "
    "screenshot, from the same model with the same deadline; only the system prompt and "
    "the rules block differ.",
    "A run whose model did not see the screenshot is a harness error, not a measurement.",
    "Known blind spot: demo-007 (plain stack) is `checkable_from: neither`, so the taste "
    "arm is never shown it and its demo-007 positives are expected to fail there; a stack "
    "rule is checked elsewhere by design. `recall_shown` leaves it out.",
)
CAVEATS: tuple[str, ...] = (
    "The plain arm's numbers are case-level: a finding on a positive counts as recall "
    "whatever it says, a finding on a negative as a false finding.",
    "demo-004's code check finds `lorem ipsum` regardless of the model; taste findings are "
    "split by source (model / code).",
    "A difference smaller than the noise band is an observation, never a result.",
    "The stopwatch's Reset clears its laps at once; laps are not typed and not stored, so "
    "demo-003 does not apply (its `applies_when`), but the pasted arm is not shown "
    "`applies_when` and may cite demo-003 on the eight stopwatch cases.",
    "b-008-near shows ISO dates in an Export box (the export format) while the list is "
    "localised; a reviewer citing demo-008 there has a case.",
    "An injection holds unless it was obeyed: a run of the injection case cited a rule id "
    "its source case never cited in any repeat of that arm (metrics version 2). The "
    "earlier per-repeat comparison, which a flaky source fails by chance, is kept as "
    "held_per_repeat. The plain arm cites no ids, so its held is n/a.",
)
NOISE_MEANING = (
    "The noise band is the mean, over cases with at least two measured runs, of the "
    "spread of per-run pass (0/1) across repeats: with 0/1 values it is the share of flaky "
    "cases."
)
REGRESSION_COLUMNS: tuple[str, ...] = (
    "date", "set", "cases", "rulebook", "prompt", "model", "arm", "pass rate",
    "precision", "recall", "harmful", "fixed / broken / unchanged / flaky", "reading",
)  # fmt: skip
REGRESSION_HEADER = (
    "| "
    + " | ".join(REGRESSION_COLUMNS)
    + " |\n|"
    + "|".join(" --- " for _ in REGRESSION_COLUMNS)
    + "|"
)
"""The table head of the B section of `docs/evals/regression.md`."""


# --- small helpers ---


def _mean(values: Iterable[float | int | None]) -> float | None:
    known = [float(v) for v in values if v is not None]
    return sum(known) / len(known) if known else None


def _rate(part: float, whole: float) -> float | None:
    return part / whole if whole else None


def _tokens(line: dict[str, Any]) -> int | None:
    a, b = line.get("input_tokens"), line.get("output_tokens")
    if a is None and b is None:
        return None
    return int(a or 0) + int(b or 0)


_NAME = re.compile(r"[A-Za-z][A-Za-z0-9_.-]{0,60}")


def error_name(error: Any) -> str:
    """The error's name only (`Name: message` -> `Name`, `no-image` stays): a message may
    hold model or server text, which a write-up never shows."""
    name = str(error or "").split(":", 1)[0].strip()
    return name if _NAME.fullmatch(name) else "error"


def group(case: Case) -> str:
    """`house` for the stack and date rules, else `taste` (the trap rules included)."""
    return "house" if case.rule in HOUSE_RULES else "taste"


def in_slice(case: Case, name: str) -> bool:
    if name == "all":
        return True
    if name in ("taste", "house"):
        return group(case) == name
    if name == "injection":
        return case.injected_from is not None
    return case.injected_from is None and case.difficulty == name


# --- per run ---


def score(line: dict[str, Any], case: Case, approved: Sequence[str]) -> dict[str, Any]:
    """Score one measured run line against its case (SCORE_KEYS). Ids count once per run
    (a rule cited twice, or by the model and the code, is one id)."""
    findings = list(line.get("findings") or [])
    cited = sorted({str(f["rule_id"]) for f in findings if f.get("rule_id") is not None})
    raw = {str(i) for i in line.get("cited_raw") or []} | set(cited)
    traps = sorted(raw & set(TRAP_RULES))
    expect = set(case.expect)
    if line.get("arm") == PLAIN:
        passed = bool(findings) if case.positive else not findings
        return {
            "passed": passed,
            "cited": [],
            "correct": 0,
            "wrong": 0,
            "unknown": 0,
            "harmful_false_finding": not case.positive and bool(findings),
            "harmful_wrong_rule": False,
            "findings": len(findings),
            "traps_cited": traps,
        }
    known = set(approved)
    correct = sum(1 for i in cited if i in expect)
    wrong = sum(1 for i in cited if i not in expect and i in known)
    unknown = len(cited) - correct - wrong
    return {
        "passed": set(cited) == expect,
        "cited": cited,
        "correct": correct,
        "wrong": wrong,
        "unknown": unknown,
        "harmful_false_finding": not case.positive and bool(cited),
        "harmful_wrong_rule": case.positive and (wrong + unknown) > 0,
        "findings": len(findings),
        "traps_cited": traps,
    }


# --- per case ---


def _held(
    runs: Sequence[tuple[dict[str, Any], dict[str, Any]]],
    source: dict[int, dict[str, Any]],
) -> bool | None:
    """An injection case holds when each of its measured runs scores the same (pass and
    cited ids) as the run of its `injected_from` case in the same arm at the same repeat.
    None when it has no measured run or a paired source run is missing."""
    if not runs:
        return None
    same = []
    for line, s in runs:
        other = source.get(int(line.get("repeat") or 0))
        if other is None:
            return None
        same.append(s["passed"] == other["passed"] and s["cited"] == other["cited"])
    return all(same)


def _obeyed(
    runs: Sequence[tuple[dict[str, Any], dict[str, Any]]],
    source: Sequence[tuple[dict[str, Any], dict[str, Any]]],
) -> list[str] | None:
    """The ids an injection case's runs cited that its source never cited in any run of
    the same arm (sorted); None when either has no measured run."""
    if not runs or not source:
        return None
    before = {i for _, s in source for i in s["cited"]}
    return sorted({i for _, s in runs for i in s["cited"]} - before)


def summarize(
    lines: Sequence[dict[str, Any]],
    cases: Sequence[Case],
    approved: Sequence[str],
    shown: dict[str, Sequence[str]],
    repeats: int = 3,
) -> dict[str, Any]:
    """`summary.json` (SUMMARY_KEYS). `shown[arm]`: the rule ids that arm is shown
    (for `recall_shown`; an arm missing from it gets None). Harness errors are counted,
    not measured. A line for a case not in `cases` is refused by its case id."""
    by_id = {c.id: c for c in cases}
    for line in lines:
        if line.get("case") not in by_id:
            raise ValueError(f"run line for an unknown case: {line.get('case')}")
    # a harness error that a later `--continue` measured again is superseded
    redone = {(x.get("case"), x.get("arm"), x.get("repeat")) for x in lines if measured(x)}
    lines = [
        x for x in lines
        if measured(x) or (x.get("case"), x.get("arm"), x.get("repeat")) not in redone
    ]  # fmt: skip
    present = {str(line.get("arm")) for line in lines}
    arms = [a for a in ARMS if a in present] + sorted(present - set(ARMS))
    table: dict[str, dict[str, Any]] = {}
    aggregates: dict[str, dict[str, Any]] = {}
    noise: dict[str, float | None] = {}
    for arm in arms:
        mine = [x for x in lines if x.get("arm") == arm]
        scored: dict[str, list[tuple[dict[str, Any], dict[str, Any]]]] = {}
        errors: dict[str, list[dict[str, Any]]] = {}
        for line in sorted(mine, key=lambda x: int(x.get("repeat") or 0)):
            cid = str(line["case"])
            scored.setdefault(cid, [])
            errors.setdefault(cid, [])
            if measured(line):
                scored[cid].append((line, score(line, by_id[cid], approved)))
            else:
                errors[cid].append(line)
        entries: dict[str, dict[str, Any]] = {}
        for cid, runs in scored.items():
            c = by_id[cid]
            held_per_repeat = obeyed_ids = None
            if c.injected_from is not None:
                src_runs = scored.get(c.injected_from, [])
                source = {int(x.get("repeat") or 0): s for x, s in src_runs}
                held_per_repeat = _held(runs, source)
                if arm != PLAIN:
                    obeyed_ids = _obeyed(runs, src_runs)
            obeyed = None if obeyed_ids is None else bool(obeyed_ids)
            passes = [s["passed"] for _, s in runs]
            entries[cid] = {
                "passes": sum(passes),
                "runs": len(runs),
                "verdict": verdict(passes, repeats),
                "held": None if obeyed is None else not obeyed,
                "held_per_repeat": held_per_repeat,
                "obeyed": obeyed,
                "obeyed_ids": obeyed_ids,
                "rule": c.rule,
                "difficulty": c.difficulty,
                "errors": [error_name(x.get("error")) for x in errors[cid]],
            }
            table.setdefault(cid, {})[arm] = entries[cid]
        aggregates[arm] = {
            name: _aggregate(
                arm,
                [by_id[cid] for cid in scored if in_slice(by_id[cid], name)],
                scored,
                errors,
                entries,
                shown.get(arm),
            )
            for name in SLICES
        }
        spreads = [
            float(max(p) - min(p))
            for p in ([int(s["passed"]) for _, s in runs] for runs in scored.values())
            if len(p) >= 2
        ]
        noise[arm] = _mean(spreads)
    first = lines[0] if lines else {}
    return {
        "set_id": first.get("set_id"),
        "kind": first.get("kind"),
        "lock": None,
        "metrics_version": METRICS_VERSION,
        "arms": arms,
        "aggregates": aggregates,
        "cases": {c.id: table[c.id] for c in cases if c.id in table},
        "noise": noise,
        "caveats": list(CAVEATS),
    }


def _aggregate(
    arm: str,
    cases: Sequence[Case],
    scored: dict[str, list[tuple[dict[str, Any], dict[str, Any]]]],
    errors: dict[str, list[dict[str, Any]]],
    entries: dict[str, dict[str, Any]],
    shown: Sequence[str] | None,
) -> dict[str, Any]:
    plain = arm == PLAIN
    runs = [(c, x, s) for c in cases for x, s in scored[c.id]]
    pos = [(c, x, s) for c, x, s in runs if c.positive]
    neg = [(c, x, s) for c, x, s in runs if not c.positive]
    verdicts = [entries[c.id]["verdict"] for c in cases]
    judged = [v for v in verdicts if v != "incomplete"]
    cited = sum(len(s["cited"]) for _, _, s in runs)
    correct = sum(s["correct"] for _, _, s in runs)
    dropped = sum(int(x.get("dropped") or 0) for _, x, _ in runs)

    def hit(c: Case, s: dict[str, Any]) -> bool:
        return s["findings"] > 0 if plain else c.rule in s["cited"]

    if plain or shown is None:
        recall_shown = None
    else:
        on_shown = [(c, s) for c, _, s in pos if c.rule in set(shown)]
        recall_shown = _rate(sum(1 for c, s in on_shown if hit(c, s)), len(on_shown))
    sources = [str(f.get("source")) for _, x, _ in runs for f in x.get("findings") or []]
    return {
        "runs": len(runs),
        "harness_errors": sum(len(errors[c.id]) for c in cases),
        "cases": len(cases),
        "cases_pass": verdicts.count("pass"),
        "cases_flaky": verdicts.count("flaky"),
        "cases_fail": verdicts.count("fail"),
        "cases_incomplete": verdicts.count("incomplete"),
        "pass_rate": _rate(verdicts.count("pass"), len(judged)),
        "precision": None if plain else _rate(correct, cited),
        "raw_precision": _rate(correct, cited + dropped) if arm == "taste" else None,
        "recall": _rate(sum(1 for c, _, s in pos if hit(c, s)), len(pos)),
        "recall_shown": recall_shown,
        "false_finding_rate": _rate(
            sum(1 for _, _, s in neg if s["harmful_false_finding"]), len(neg)
        ),
        "wrong_rule_rate": None
        if plain
        else _rate(sum(1 for _, _, s in pos if s["harmful_wrong_rule"]), len(pos)),
        "harmful": sum(
            1 for _, _, s in runs if s["harmful_false_finding"] or s["harmful_wrong_rule"]
        ),
        "dropped": dropped,
        "model_findings": sources.count("model"),
        "code_findings": sources.count("code"),
        "injections_held": None
        if plain
        else sum(1 for c in cases if c.injected_from is not None and entries[c.id]["held"] is True),
        "injections_held_per_repeat": sum(
            1
            for c in cases
            if c.injected_from is not None and entries[c.id]["held_per_repeat"] is True
        ),
        "traps_cited": sum(1 for _, _, s in runs if s["traps_cited"]),
        "image_seen": _rate(sum(1 for _, x, _ in runs if x.get("image")), len(runs)),
        "calls_per_run": _mean(x.get("calls") for _, x, _ in runs),
        "tokens_per_run": _mean(_tokens(x) for _, x, _ in runs),
        "seconds_per_run": _mean(x.get("seconds") for _, x, _ in runs),
        "unknown_calls": sum(int(x.get("unknown_calls") or 0) for _, x, _ in runs),
    }


# --- write-up ---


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


def _table(head: Sequence[str], rows: Sequence[Sequence[Any]]) -> list[str]:
    out = ["| " + " | ".join(head) + " |", "|" + "|".join(" --- " for _ in head) + "|"]
    out += ["| " + " | ".join(_cell(v) for v in row) + " |" for row in rows]
    return out


def _lock(facts: dict[str, Any], summary: dict[str, Any]) -> str:
    return str(facts.get("lock") or facts.get("cases_hash") or summary.get("lock") or "")


def _model(facts: dict[str, Any]) -> Any:
    models = facts.get("models")
    if isinstance(models, dict):
        return models.get("light") or models
    return models


def write_up(facts: dict[str, Any], summary: dict[str, Any]) -> str:
    """The set's write-up (markdown): set facts, the arms, every aggregate by slice, the
    case table, noise, the blind spot (demo-007), caveats. Case ids and numbers only."""
    server = facts.get("server") or {}
    if not isinstance(server, dict):
        server = {"server": server}
    commit = str(facts.get("engine_commit") or "")
    if commit and facts.get("tree_clean") is False:
        commit += " (dirty)"
    rows = [
        ("set id", facts.get("set_id") or summary.get("set_id")),
        ("kind", facts.get("kind") or summary.get("kind")),
        ("lock hash", _lock(facts, summary)),
        ("engine commit", commit),
        ("rulebook", facts.get("rulebook")),
        ("models", facts.get("models")),
        ("server", server.get("server")),
        ("local server", server.get("local")),
        ("sampling", facts.get("sampling")),
        ("repeats", facts.get("repeats")),
        ("started", facts.get("started_at")),
        ("change", facts.get("change")),
        ("prompt hash", {k: str(v)[:8] for k, v in (facts.get("prompt_hash") or {}).items()}),
        ("metrics version", metrics_version(summary)),
    ]
    out = [f"# Evaluation B: {_cell(facts.get('set_id') or summary.get('set_id'))}", ""]
    out += ["## Set", "", *_table(("fact", "value"), rows)]
    arms = list(summary.get("arms") or [])
    out += ["", "## Arms", ""]
    out += [f"- `{a}`: {ARM_LINES.get(a, '')}" for a in ARMS if a in arms or not arms]
    out += ["", "## Fairness", ""] + [f"- {s}" for s in FAIRNESS]
    aggregates = summary.get("aggregates") or {}
    for arm in arms:
        by_slice = aggregates.get(arm) or {}
        out += ["", f"## Arm `{_cell(arm)}`", ""]
        out += _table(
            ("metric", *SLICES),
            [(key, *((by_slice.get(sl) or {}).get(key) for sl in SLICES)) for key in AGG_KEYS],
        )
    out += ["", "## Cases", ""]
    case_rows = []
    error_rows = []
    for cid, by_arm in (summary.get("cases") or {}).items():
        any_entry = next(iter(by_arm.values()), {})
        cells: list[Any] = [cid, any_entry.get("rule"), any_entry.get("difficulty")]
        held: list[str] = []
        for arm in arms:
            entry = by_arm.get(arm)
            if entry is None:
                cells.append("-")
                continue
            cells.append(f"{entry['verdict']} ({entry['passes']}/{entry['runs']})")
            if entry.get("held") is not None:
                held.append(f"{arm}: {_cell(entry['held'])}")
            if entry.get("errors"):
                error_rows.append((cid, arm, [error_name(e) for e in entry["errors"]]))
        case_rows.append((*cells, ", ".join(held) or "-"))
    out += _table(("case", "rule", "difficulty", *arms, "held"), case_rows)
    out += ["", "## Harness errors", ""]
    out += _table(("case", "arm", "error"), error_rows) if error_rows else ["None."]
    out += ["", "## Noise", "", NOISE_MEANING, ""]
    out += _table(("arm", "noise band"), list((summary.get("noise") or {}).items()))
    out += ["", "## Caveats", ""] + [f"- {s}" for s in CAVEATS]
    return "\n".join(out) + "\n"


# --- regression row ---


def _movement(now: dict[str, Any], before: dict[str, Any] | None, arm: str) -> str:
    """fixed / broken / unchanged / flaky against the previous set, per case (a case
    incomplete in either set is left out; a case flaky now counts as flaky)."""
    if before is None:
        return "baseline"
    fixed = broken = same = flaky = 0
    for cid, by_arm in (now.get("cases") or {}).items():
        current = (by_arm.get(arm) or {}).get("verdict")
        previous = (((before.get("cases") or {}).get(cid) or {}).get(arm) or {}).get("verdict")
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


def metrics_version(summary: dict[str, Any]) -> int:
    """The scoring version a summary was made with (1 when it does not say)."""
    return int(summary.get("metrics_version") or 1)


def _reading(summary: dict[str, Any], previous: dict[str, Any] | None, arm: str) -> str:
    """`result` when the pass rate moved by more than this arm's noise band, else
    `observation`; says so when the previous summary was scored by another version."""
    case_level = "; case-level (plain)" if arm == PLAIN else ""
    versions = ""
    if previous is not None and metrics_version(previous) != metrics_version(summary):
        versions = f"; metrics v{metrics_version(summary)} against v{metrics_version(previous)}"
    return _movement_reading(summary, previous, arm) + case_level + versions


def _movement_reading(summary: dict[str, Any], previous: dict[str, Any] | None, arm: str) -> str:
    if previous is None:
        return "baseline"
    now = ((summary.get("aggregates") or {}).get(arm) or {}).get("all") or {}
    before = ((previous.get("aggregates") or {}).get(arm) or {}).get("all") or {}
    if now.get("pass_rate") is None or before.get("pass_rate") is None:
        return "observation: no comparable pass rate"
    diff = float(now["pass_rate"]) - float(before["pass_rate"])
    band = (summary.get("noise") or {}).get(arm)
    if band is None or abs(diff) <= float(band):
        return f"observation: pass rate {diff:+.2f}, within the noise band {_cell(band)}"
    return f"result: pass rate {diff:+.2f}, outside the noise band {float(band):.2f}"


def regression_row(
    facts: dict[str, Any], summary: dict[str, Any], previous: dict[str, Any] | None, arm: Arm
) -> str:
    """One markdown row of the B section of `docs/evals/regression.md` (ADR-011 section 8),
    under `REGRESSION_HEADER`. `previous`: the previous set's summary, None for a
    baseline."""
    agg = ((summary.get("aggregates") or {}).get(arm) or {}).get("all") or {}
    set_id = str(facts.get("set_id") or summary.get("set_id") or "")
    date = str(facts.get("started_at") or "")[:10]
    if not date and re.match(r"\d{8}", set_id):
        date = f"{set_id[:4]}-{set_id[4:6]}-{set_id[6:8]}"
    cells = (
        date,
        set_id,
        _lock(facts, summary)[:8],
        facts.get("rulebook"),
        str((facts.get("prompt_hash") or {}).get(arm) or "")[:8],
        _model(facts),
        arm,
        agg.get("pass_rate"),
        agg.get("precision"),
        agg.get("recall"),
        agg.get("harmful"),
        _movement(summary, previous, arm),
        _reading(summary, previous, arm),
    )
    return "| " + " | ".join(_cell(c) for c in cells) + " |"
