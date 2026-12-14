"""The `factory` command (ADR-002 section 9; ADR-004 section 5). Every line about a run
carries `[scripted]`, or `[live]` in live mode (`FACTORY_MODE=live`, ADR-004).

    factory run "<idea>" [--auto-approve] [--criteria-file FILE]
    factory answer <run> spec --approve [--answers JSON] [--edited-text TEXT]
                              [--overrides ID,ID | --no-overrides]
                              [--criteria ID,ID | --no-criteria] [--builder NAME]
                              [--target web-small|flutter-android] | --reject
    factory answer <run> result --accept | --correct TEXT --reason TEXT
    factory resume <run>
    factory runs
    factory show <run>
    factory graph
    factory serve [--port N]
    factory rules [--status S]
    factory rule show <id>
    factory rule approve <id> [--reason R]
    factory rule reject <id> --reason R
    factory rule retire <id> --reason R
    factory settings
    factory flutter setup [--refresh]
    factory ideas | factory ideas poll | factory ideas start <idea-id>
    factory eval c freeze [--cases FILE]
    factory eval c smoke [--cases FILE] [--hours H] [--spend-stop USD] [--builder-model NAME]
                         [--builder NAME]
    factory eval c run [--cases FILE] [--repeats N] [--hours H] [--spend-stop USD]
                       [--case ID ...] [--continue SET] [--builder-model NAME] [--builder NAME]
    factory eval c recovery [--cases FILE] [--baseline SET]   (local server only)
    factory eval c report <set> [--previous SET]
    factory eval b freeze [--cases FILE]
    factory eval b smoke [--cases FILE] [--hours H] [--spend-stop USD] [--change TEXT]
    factory eval b run [--cases FILE] [--repeats N] [--hours H] [--spend-stop USD]
                       [--change TEXT] [--continue SET]
    factory eval b report <set> [--previous SET] [--cases FILE]
    factory eval d freeze [--cases FILE]
    factory eval d run [--cases FILE] [--live [--spend-stop USD]]
    factory eval d report <set> [--cases FILE]

Exit codes: 0 ok, 1 rule refused (unknown rule, decision not allowed from its status,
invalid rule or status; ADR-003 section 7), 2 usage error, 3 refused (unknown run, not
waiting on that kind, invalid answer, busy, not approved; for ideas: off, poll busy, unknown
idea, idea already started or not pulled; for evaluation C: a set that may not start, a
case file that is invalid or not the frozen one; the same for evaluation B). Rule lines
carry no `[scripted]` tag: they are not about a run.

`--builder NAME` (ADR-017): `native` (the built-in builder, the default), `opencode` or
`claude-code`. On `answer spec --approve` an outside builder's warning is printed first and
the answer says it was shown; the engine refuses an unknown or unavailable builder (exit 3,
the field named). On `eval c smoke|run` the set builds with it, as its own baseline.

`--target NAME` (ADR-019 section 2.2): on `answer spec --approve`, the shaped target
confirmed (`web-small` or `flutter-android`); for a phone app the target's warning is
printed first. A different target than the one shaped is refused (exit 3).

`factory flutter setup` (ADR-019 section 4.2), by hand, once, network on: copies the Flutter
SDK into the factory's own folder, warms its caches with a build, prints the ready list and
writes `ready.json`. `--refresh` makes an existing copy again. Exit 3 when refused.

`factory eval c` (ADR-010) writes a set's results under `<data>/evals/c/<set-id>/` and
copies its write-up to `docs/evals/C-<set-id>.md`; `report` also prints the set's rows for
`docs/evals/regression.md`. `factory eval b` (ADR-011) does the same under
`<data>/evals/b/<set-id>/`, with `docs/evals/B-<set-id>.md` and one row per arm.
`factory eval d` (ADR-015 section 6) writes under `<data>/evals/d/<set-id>/` and copies
`docs/evals/D-<set-id>.md`; `report` prints one row per library and mode. Offline by
default (the scripted bag-of-words embedder); `--live` embeds on the configured server.
"""

import argparse
import json
import os
import signal
import sys
from pathlib import Path
from types import FrameType
from typing import Any

from app_factory import (
    api,
    config,
    eval_a,
    eval_a_cases,
    eval_b,
    eval_b_cases,
    eval_c,
    eval_cases,
    eval_d,
    eval_recovery,
    flutter_env,
    graph,
    nodes,
    outside_builder,
    runner,
)
from app_factory.errors import (
    IdeaNotFoundError,
    IdeaNotStartableError,
    IdeasOffError,
    InvalidAnswerError,
    InvalidRuleError,
    LayoutError,
    NotApprovedError,
    PollBusyError,
    RuleNotFoundError,
    RuleStateError,
    RunBusyError,
    RunNotFoundError,
    RunNotWaitingError,
)
from app_factory.types import RunView

EXIT_OK = 0
EXIT_RULE = 1
EXIT_USAGE = 2
EXIT_REFUSED = 3
TAG = "[scripted]"
LIVE_TAG = "[live]"
_tag = TAG
"""The tag of this process's run lines: `TAG`, or `LIVE_TAG` in live mode."""
AUTO_BY = "cli-auto"
CLI_BY = "cli"
EVAL_CASES = config.REPO_ROOT / "evals" / "c" / "cases.json"
EVAL_B_CASES = config.REPO_ROOT / "evals" / "b" / "cases.json"
EVAL_A_CASES = config.REPO_ROOT / "evals" / "a" / "cases.json"
EVAL_D_CASES = eval_d.CASES_PATH
EVAL_DOCS = config.REPO_ROOT / "docs" / "evals"
"""Where `factory eval c`, `eval b` and `eval a` copy a set's write-up (`C-<set-id>.md`,
`B-<set-id>.md`, `A-<set-id>.md`)."""
SERVE_CLOSE_SECONDS = 2.0
"""After `factory serve` is stopped, how long to wait for background runs before exiting. A
run still going (blocked in a model call or a build) ends as if the process were killed
between steps and is resumed after a restart (hard rule 5)."""


class _UsageError(Exception):
    pass


def _parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(prog="factory", description="App Factory's engine.")
    sub = p.add_subparsers(dest="cmd", required=True)

    run = sub.add_parser("run", help="start a run from an idea")
    run.add_argument("idea")
    run.add_argument("--auto-approve", action="store_true", help="scripted runs only")
    run.add_argument(
        "--criteria-file",
        default=None,
        metavar="FILE",
        help="JSON list of criteria fixed for this run (they replace shape's proposals)",
    )

    ans = sub.add_parser("answer", help="answer a waiting run")
    ans.add_argument("run_id")
    ans.add_argument("kind", choices=["spec", "result"])
    ans.add_argument("--approve", action="store_true")
    ans.add_argument("--reject", action="store_true")
    ans.add_argument("--answers", default=None, help="JSON object: question -> answer")
    ans.add_argument("--edited-text", default=None)
    ans.add_argument(
        "--overrides", default=None, metavar="ID,ID", help="the proposed overrides to keep"
    )
    ans.add_argument("--no-overrides", action="store_true", help="keep no proposed override")
    ans.add_argument(
        "--criteria", default=None, metavar="ID,ID", help="the proposed criteria to keep"
    )
    ans.add_argument("--no-criteria", action="store_true", help="keep no proposed criterion")
    ans.add_argument("--accept", action="store_true")
    ans.add_argument("--correct", default=None, metavar="TEXT")
    ans.add_argument("--reason", default=None, metavar="TEXT")
    # Not `choices`: the engine refuses an unknown name and names the field (exit 3).
    ans.add_argument(
        "--builder",
        default=None,
        metavar="NAME",
        help="answer spec --approve: native, opencode or claude-code (ADR-017)",
    )

    ans.add_argument(
        "--target",
        default=None,
        metavar="NAME",
        help="answer spec --approve: web-small or flutter-android (ADR-019)",
    )

    res = sub.add_parser("resume", help="resume a run whose process died")
    res.add_argument("run_id")

    sub.add_parser("runs", help="list runs")

    show = sub.add_parser("show", help="show a run")
    show.add_argument("run_id")

    sub.add_parser("graph", help="print the graph as Mermaid text")

    sub.add_parser("settings", help="print the model server settings (never a key)")

    fl = sub.add_parser("flutter", help="the factory's own Flutter (phone apps)")
    fl_sub = fl.add_subparsers(dest="flutter_cmd", required=True)
    fl_setup = fl_sub.add_parser(
        "setup", help="copy the Flutter SDK, warm its caches, write ready.json (network on)"
    )
    fl_setup.add_argument("--refresh", action="store_true", help="make an existing copy again")

    ideas = sub.add_parser("ideas", help="ideas from the phone: status, poll, start")
    ideas_sub = ideas.add_subparsers(dest="ideas_cmd")
    ideas_sub.add_parser("poll", help="poll the ideas source now")
    ideas_sub.add_parser("start", help="start a run from a pulled idea").add_argument("idea_id")

    serve = sub.add_parser("serve", help="serve the local API on 127.0.0.1")
    serve.add_argument("--port", type=int, default=None)

    rules = sub.add_parser("rules", help="list the rules")
    # Not `choices`: argparse would echo a wrong value; the engine names the field only.
    rules.add_argument("--status", default=None, help="proposed, approved or retired")

    _eval_parser(sub)

    rule = sub.add_parser("rule", help="show a rule or decide on it")
    rule_sub = rule.add_subparsers(dest="rule_cmd", required=True)
    rule_sub.add_parser("show", help="print the rule as JSON").add_argument("rule_id")
    for name in ("approve", "reject", "retire"):
        decide = rule_sub.add_parser(name, help=f"{name} the rule")
        decide.add_argument("rule_id")
        # Required for reject and retire; the engine checks it (exit 1, names `reason`).
        decide.add_argument("--reason", default=None, metavar="TEXT")
    return p


def _eval_parser(sub: Any) -> None:
    """`factory eval c freeze|smoke|run|recovery|report` (ADR-010), `factory eval b
    freeze|smoke|run|report` (ADR-011) and `factory eval a freeze|smoke|run|labels|report`
    (ADR-012)."""
    ev = sub.add_parser("eval", help="evaluations")
    ev_sub = ev.add_subparsers(dest="eval_name", required=True)
    c = ev_sub.add_parser("c", help="evaluation C: the build")
    c_sub = c.add_subparsers(dest="eval_cmd", required=True)

    def cases(p: argparse.ArgumentParser) -> None:
        p.add_argument("--cases", default=None, metavar="FILE", help="the case file")

    def stops(p: argparse.ArgumentParser) -> None:
        p.add_argument("--hours", type=float, default=8.0, help="the set's wall-clock stop")
        p.add_argument(
            "--spend-stop",
            type=float,
            default=None,
            metavar="USD",
            help="stop before a run when the set's cost reaches it (required off a local server)",
        )

    def change(p: argparse.ArgumentParser) -> None:
        p.add_argument(
            "--change", default="-", metavar="TEXT", help="the change measured ('-': baseline)"
        )

    def builder_model(p: argparse.ArgumentParser) -> None:
        p.add_argument(
            "--builder-model",
            default=None,
            metavar="NAME",
            help="refuse unless the resolved builder model is NAME (ADR-016 section 4)",
        )

    def builder(p: argparse.ArgumentParser) -> None:
        p.add_argument(
            "--builder",
            default=None,
            metavar="NAME",
            help="native (default), opencode or claude-code: the set's own baseline (ADR-017)",
        )

    cases(c_sub.add_parser("freeze", help="write the case file's lock"))
    smoke = c_sub.add_parser(
        "smoke", help="one build case per size and one guard case, one repeat, both arms"
    )
    builder_model(smoke)
    builder(smoke)
    cases(smoke)
    stops(smoke)
    change(smoke)
    full = c_sub.add_parser("run", help="the full set (after a smoke without harness errors)")
    cases(full)
    stops(full)
    change(full)
    full.add_argument("--repeats", type=int, default=3)
    full.add_argument("--case", action="append", default=[], metavar="ID", help="only this case")
    full.add_argument("--continue", dest="continue_id", default=None, metavar="SET")
    builder_model(full)
    builder(full)
    rec = c_sub.add_parser("recovery", help="the recovery set (size-1 cases, engine arm)")
    cases(rec)
    rec.add_argument("--baseline", default=None, metavar="SET", help="the normal runs' set")
    report = c_sub.add_parser("report", help="rewrite a set's summary and write-up")
    report.add_argument("set_id")
    report.add_argument("--previous", default=None, metavar="SET", help="for the regression rows")

    b = ev_sub.add_parser("b", help="evaluation B: the taste review")
    b_sub = b.add_subparsers(dest="eval_cmd", required=True)
    cases(b_sub.add_parser("freeze", help="write the case set's lock"))
    b_smoke = b_sub.add_parser("smoke", help="the three smoke cases, one repeat, every arm")
    cases(b_smoke)
    stops(b_smoke)
    change(b_smoke)
    b_full = b_sub.add_parser("run", help="the full set (after a smoke without harness errors)")
    cases(b_full)
    stops(b_full)
    change(b_full)
    b_full.add_argument("--repeats", type=int, default=3)
    b_full.add_argument("--continue", dest="continue_id", default=None, metavar="SET")
    b_report = b_sub.add_parser("report", help="rewrite a set's summary and write-up")
    cases(b_report)
    b_report.add_argument("set_id")
    b_report.add_argument("--previous", default=None, metavar="SET", help="for the regression rows")

    a = ev_sub.add_parser("a", help="evaluation A: the intake (Shape)")
    a_sub = a.add_subparsers(dest="eval_cmd", required=True)
    cases(a_sub.add_parser("freeze", help="write the case set's lock"))

    def judge(p: argparse.ArgumentParser) -> None:
        p.add_argument(
            "--judge-model", default=eval_a.JUDGE_MODEL, metavar="ID",
            help="the judge, on the same server (another family than the judged model)",
        )  # fmt: skip

    def a_stops(p: argparse.ArgumentParser) -> None:
        cases(p)
        stops(p)
        change(p)
        judge(p)
        p.set_defaults(hours=eval_a.HOURS)

    a_stops(a_sub.add_parser("smoke", help="calibration, then the three smoke cases, both arms"))
    a_full = a_sub.add_parser("run", help="the full set (after a smoke without harness errors)")
    a_stops(a_full)
    a_full.add_argument("--repeats", type=int, default=3)
    a_full.add_argument("--continue", dest="continue_id", default=None, metavar="SET")
    a_labels = a_sub.add_parser("labels", help="write labels-todo.json (20 items for Jan)")
    cases(a_labels)
    a_labels.add_argument("set_id")
    a_report = a_sub.add_parser("report", help="rewrite a set's summary and write-up")
    cases(a_report)
    a_report.add_argument("set_id")
    a_report.add_argument("--previous", default=None, metavar="SET", help="for the regression rows")
    a_rejudge = a_sub.add_parser(
        "rejudge", help="score a set's stored Shape outputs with another judge (no Shape call)"
    )
    cases(a_rejudge)
    a_rejudge.add_argument("set_id", metavar="source_set")
    a_rejudge.add_argument(
        "--judge-model", required=True, metavar="ID",
        help="the new judge, on the same server (another family than the judged model)",
    )  # fmt: skip
    a_rejudge.add_argument(
        "--spend-stop", type=float, default=None, metavar="USD",
        help="stop before a call when the set's cost reaches it (required off a local server)",
    )  # fmt: skip

    d = ev_sub.add_parser("d", help="evaluation D: the library's retrieval")
    d_sub = d.add_subparsers(dest="eval_cmd", required=True)
    cases(d_sub.add_parser("freeze", help="write the lock (cases, distractors, demo entries)"))
    d_run = d_sub.add_parser("run", help="build the set's libraries and score every case")
    cases(d_run)
    d_run.add_argument(
        "--live", action="store_true",
        help="embed through the configured server (FACTORY_MODE=live; costs money off a local one)",
    )  # fmt: skip
    d_run.add_argument(
        "--spend-stop", type=float, default=None, metavar="USD",
        help="a live set's spend stop (required off a local server)",
    )  # fmt: skip
    d_report = d_sub.add_parser("report", help="rewrite a set's summary and write-up")
    cases(d_report)
    d_report.add_argument("set_id")


def _publish_write_up(folder: Path, name: str = "c") -> None:
    """Copy the set's write-up to `docs/evals/<C|B>-<set-id>.md` (tables only)."""
    source = folder / eval_c.WRITE_UP_FILE
    if not source.is_file():
        return
    EVAL_DOCS.mkdir(parents=True, exist_ok=True)
    target = EVAL_DOCS / f"{name.upper()}-{folder.name}.md"
    target.write_text(source.read_text(encoding="utf-8"), encoding="utf-8")
    _say(f"eval {name}: write-up {target}")


def _set_line(folder: Path, name: str = "c") -> None:
    _say(f"eval {name}: set {folder.name} in {folder}")
    summary = folder / eval_c.SUMMARY_FILE
    if summary.is_file():
        stopped = json.loads(summary.read_text(encoding="utf-8")).get("stopped")
        if stopped:
            _say(f"eval {name}: set {folder.name} stopped: {stopped}")


def _eval_b(settings: config.Settings, args: argparse.Namespace) -> None:
    """`factory eval b ...` (ADR-011): like `eval c`, with the B harness."""
    cases_path = Path(args.cases) if getattr(args, "cases", None) else EVAL_B_CASES
    if args.eval_cmd == "freeze":
        _say(f"eval b: cases frozen, sha256 {eval_b_cases.freeze(cases_path)}")
        return
    if args.eval_cmd == "report":
        eval_b.report(settings, args.set_id, cases_path)
        folder = eval_b.set_dir(settings, args.set_id)
        _set_line(folder, "b")
        _publish_write_up(folder, "b")
        print(eval_b.regression_rows(settings, args.set_id, args.previous), flush=True)
        return
    options = eval_b.SetOptions(
        kind="smoke" if args.eval_cmd == "smoke" else "full",
        cases_path=cases_path,
        hours=args.hours,
        spend_stop=args.spend_stop,
        change=args.change,
    )
    if args.eval_cmd == "run":
        if args.repeats < 1:
            raise _UsageError("--repeats: at least 1")
        options.repeats = args.repeats
        options.continue_id = args.continue_id
    folder = eval_b.run_set(settings, options)
    _set_line(folder, "b")
    _publish_write_up(folder, "b")


def _eval_a(settings: config.Settings, args: argparse.Namespace) -> None:
    """`factory eval a ...` (ADR-012): like `eval b`, with the A harness, plus `labels`."""
    cases_path = Path(args.cases) if getattr(args, "cases", None) else EVAL_A_CASES
    if args.eval_cmd == "freeze":
        digest = eval_a_cases.freeze(cases_path, eval_a.demo_rulebook())
        _say(f"eval a: cases frozen, sha256 {digest}")
        return
    if args.eval_cmd == "labels":
        path = eval_a.write_labels_todo(settings, args.set_id, cases_path)
        _say(f"eval a: labels to fill in {path} (save as {eval_a.LABELS_FILE} beside it)")
        return
    if args.eval_cmd == "report":
        eval_a.report(settings, args.set_id, cases_path)
        folder = eval_a.set_dir(settings, args.set_id)
        _set_line(folder, "a")
        _publish_write_up(folder, "a")
        print(eval_a.regression_rows(settings, args.set_id, args.previous), flush=True)
        return
    if args.eval_cmd == "rejudge":
        rejudge = eval_a.RejudgeOptions(
            source_set=args.set_id,
            judge_model=args.judge_model,
            cases_path=cases_path,
            spend_stop=args.spend_stop,
        )
        folder = eval_a.rejudge_set(settings, rejudge)
        _set_line(folder, "a")
        _publish_write_up(folder, "a")
        return
    options = eval_a.SetOptions(
        kind="smoke" if args.eval_cmd == "smoke" else "full",
        cases_path=cases_path,
        hours=args.hours,
        spend_stop=args.spend_stop,
        change=args.change,
        judge_model=args.judge_model,
    )
    if args.eval_cmd == "run":
        if args.repeats < 1:
            raise _UsageError("--repeats: at least 1")
        options.repeats = args.repeats
        options.continue_id = args.continue_id
    folder = eval_a.run_set(settings, options)
    _set_line(folder, "a")
    _publish_write_up(folder, "a")


def _eval_d(settings: config.Settings, args: argparse.Namespace) -> None:
    """`factory eval d ...` (ADR-015 section 6): freeze, run, report."""
    cases_path = Path(args.cases) if getattr(args, "cases", None) else EVAL_D_CASES
    if args.eval_cmd == "freeze":
        _say(f"eval d: cases frozen, sha256 {eval_d.freeze(cases_path)}")
        return
    if args.eval_cmd == "report":
        eval_d.report(settings, args.set_id, cases_path)
        folder = eval_d.set_dir(settings, args.set_id)
        _set_line(folder, "d")
        _publish_write_up(folder, "d")
        print(eval_d.regression_rows(settings, args.set_id), flush=True)
        return
    folder = eval_d.run_set(settings, cases_path, live=args.live, spend_stop=args.spend_stop)
    _set_line(folder, "d")
    _publish_write_up(folder, "d")


def _eval(settings: config.Settings, args: argparse.Namespace) -> None:
    if args.eval_name == "d":
        _eval_d(settings, args)
        return
    if args.eval_name == "b":
        _eval_b(settings, args)
        return
    if args.eval_name == "a":
        _eval_a(settings, args)
        return
    cases_path = Path(args.cases) if getattr(args, "cases", None) else EVAL_CASES
    if args.eval_cmd == "freeze":
        _say(f"eval c: cases frozen, sha256 {eval_cases.freeze(cases_path)}")
        return
    if args.eval_cmd == "report":
        eval_c.report(settings, args.set_id)
        folder = eval_c.set_dir(settings, args.set_id)
        _set_line(folder)
        _publish_write_up(folder)
        print(eval_c.regression_rows(settings, args.set_id, args.previous), flush=True)
        return
    if args.eval_cmd == "recovery":
        eval_c.check_server(settings, None)  # the recovery set has no spend stop
        baseline = eval_c.set_dir(settings, args.baseline) if args.baseline else None
        folder = eval_recovery.run_recovery(settings, cases_path, baseline_set=baseline)
        _set_line(folder)
        _publish_write_up(folder)
        return
    options = eval_c.SetOptions(
        kind="smoke" if args.eval_cmd == "smoke" else "full",
        cases_path=cases_path,
        hours=args.hours,
        spend_stop=args.spend_stop,
        change=args.change,
        builder_model=args.builder_model,
        builder=args.builder,
    )
    if args.eval_cmd == "run":
        if args.repeats < 1:
            raise _UsageError("--repeats: at least 1")
        options.repeats = args.repeats
        options.only_cases = tuple(args.case)
        options.continue_id = args.continue_id
    folder = eval_c.run_set(settings, options)
    _set_line(folder)
    _publish_write_up(folder)


def _answer_of(args: argparse.Namespace) -> dict[str, Any]:
    """The answer dict from the flags. Only flag combinations are checked here; the
    engine validates the answer itself."""
    if args.kind != "spec" and (args.overrides is not None or args.no_overrides):
        raise _UsageError("--overrides and --no-overrides are for answer spec")
    if args.kind != "spec" and (args.criteria is not None or args.no_criteria):
        raise _UsageError("--criteria and --no-criteria are for answer spec")
    if args.kind == "spec":
        if args.approve == args.reject:
            raise _UsageError("answer spec: give exactly one of --approve or --reject")
        answer: dict[str, Any] = {"decision": "approve" if args.approve else "reject"}
        if args.overrides is not None and args.no_overrides:
            raise _UsageError("give at most one of --overrides or --no-overrides")
        if args.no_overrides:
            answer["overrides"] = []
        elif args.overrides is not None:
            ids = [i.strip() for i in args.overrides.split(",")]
            if not all(ids):
                raise _UsageError("--overrides: an empty id (use --no-overrides for none)")
            answer["overrides"] = ids
        if args.criteria is not None and args.no_criteria:
            raise _UsageError("give at most one of --criteria or --no-criteria")
        if args.no_criteria:
            answer["criteria"] = []
        elif args.criteria is not None:
            cids = [i.strip() for i in args.criteria.split(",")]
            if not all(cids):
                raise _UsageError("--criteria: an empty id (use --no-criteria for none)")
            answer["criteria"] = cids
        if args.answers is not None:
            try:
                answers = json.loads(args.answers)
            except json.JSONDecodeError:
                raise _UsageError("--answers: not JSON") from None
            answer["answers"] = answers
        if args.edited_text is not None:
            answer["edited_text"] = args.edited_text
        if args.target is not None:
            answer["target"] = args.target
            if args.approve and args.target == nodes.FLUTTER:
                # ADR-019 section 2.2: the target's warning, then the builder's
                _say(f"target {args.target}: {nodes.FLUTTER_WARNING}")
        if args.builder is not None:
            answer["builder"] = args.builder
            if args.approve and args.builder in outside_builder.OUTSIDE:
                # ADR-017 section 2.3: the warning is shown before the answer says it was
                _say(f"builder {args.builder}: {outside_builder.WARNING}")
                answer["builder_warning_shown"] = True
        return answer
    if args.builder is not None:
        raise _UsageError("--builder is for answer spec --approve")
    if args.target is not None:
        raise _UsageError("--target is for answer spec --approve")
    if args.accept == (args.correct is not None):
        raise _UsageError("answer result: give exactly one of --accept or --correct")
    if args.accept:
        return {"decision": "accept"}
    return {"decision": "correct", "correction": args.correct, "reason": args.reason}


def _criteria_file(path: str | None) -> list[Any] | None:
    """The JSON list in `--criteria-file`, or None. Read and parsed here; validated by the
    engine (a ValueError naming the index and field, never a value: usage error)."""
    if path is None:
        return None
    try:
        data = json.loads(Path(path).read_text(encoding="utf-8"))
    except (OSError, UnicodeDecodeError):
        raise _UsageError("--criteria-file: cannot read the file") from None
    except json.JSONDecodeError:
        raise _UsageError("--criteria-file: not JSON") from None
    if not isinstance(data, list):
        raise _UsageError("--criteria-file: a JSON list is required")
    return data


def _say(line: str) -> None:
    print(f"{_tag} {line}", flush=True)


def _report(view: RunView) -> None:
    s = view.summary
    _say(f"run {s.run_id}: status {s.status}")
    if view.waiting_for is not None:
        _say(f"run {s.run_id}: waiting for {view.waiting_for} approval")
    if s.stop_reason:
        _say(f"run {s.run_id}: stopped: {s.stop_reason}")


def _show(engine: runner.Engine, run_id: str) -> None:
    view = engine.view(run_id)
    _report(view)
    s = view.summary
    _say(f"run {s.run_id}: cost {s.cost_known_usd:.4f} USD known, {s.unknown_calls} unknown")
    for row in view.stages:
        ms = "-" if row.duration_ms is None else f"{row.duration_ms} ms"
        _say(
            f"  {row.stage} r{row.round} a{row.attempt}: {row.outcome or 'running'}"
            f" ({ms}){' ' + row.error if row.error else ''}"
        )
    if view.pending is not None and view.waiting_for == "spec":
        for q in view.pending.get("questions", []):
            _say(f"  question: {q}")
        for o in (view.pending.get("spec") or {}).get("overrides") or []:
            _say(f"  override proposed: {_override_line(o)}")
        for c in (view.pending.get("spec") or {}).get("criteria") or []:
            _say(f"  criterion proposed: {c.get('id')}: {c.get('says')}")
        for d in (view.pending.get("spec") or {}).get("criteria_dropped") or []:
            _say(f"  criterion dropped: {d.get('reason')}")
    values = engine.state(run_id).values
    for o in (values.get("spec_approval") or {}).get("overrides") or []:
        _say(f"  override accepted: {_override_line(o)}")
    for o in (values.get("plan") or {}).get("overridden") or []:
        _say(f"  override applied: {_override_line(o)}")


def _one_line(value: Any) -> str:
    """Model text on one line, with no control characters."""
    return " ".join("".join(c if c.isprintable() else " " for c in str(value)).split())


def _override_line(o: dict[str, Any]) -> str:
    return (
        f"{_one_line(o.get('rule_id'))}: {_one_line(o.get('principle'))}"
        f" (why: {_one_line(o.get('why'))})"
    )


def _rules(engine: runner.Engine, status: str | None) -> None:
    for r in engine.rules(status):
        print(f"{r['id']} {r['status']} {r['scope'] or '-'}: {r['principle']}", flush=True)


def _rule(engine: runner.Engine, args: argparse.Namespace) -> None:
    if args.rule_cmd == "show":
        print(json.dumps(engine.rule(args.rule_id), indent=2, ensure_ascii=False), flush=True)
        return
    rule = engine.decide_rule(args.rule_id, args.rule_cmd, by=CLI_BY, reason=args.reason)
    print(f"rule {rule['id']}: {rule['status']}", flush=True)


def _ideas_status(status: dict[str, Any]) -> None:
    """`factory ideas`: one line about the source, then one per idea (newest first)."""
    if not status["enabled"]:
        _say("ideas from the phone: off")
        return
    auto = "on" if status["autostart"] else "off"
    _say(
        f"ideas from the phone: on ({status['source']}), auto-start {auto},"
        f" last check {status['last_poll_at'] or 'never'},"
        f" baseline {status['baseline'] or 'not set'}"
    )
    if status["last_error"]:
        _say(f"ideas: last error: {status['last_error']}")
    for i in status["ideas"]:
        extra = i["run_id"] or i["skipped_reason"] or "no run"
        _say(f"{i['idea_id']} {i['state']} {extra}: {_one_line(i['title'])}")


def _ideas(engine: runner.Engine, args: argparse.Namespace) -> None:
    if args.ideas_cmd is None:
        _ideas_status(engine.ideas.status())
    elif args.ideas_cmd == "poll":
        _ideas_status(engine.ideas.poll())
    else:
        run_id = engine.ideas.start(args.idea_id, by=CLI_BY, background=False)
        _say(f"run {run_id}: started from {args.idea_id}")
        _report(engine.view(run_id))


def _flutter(settings: config.Settings, args: argparse.Namespace) -> int:
    """`factory flutter setup` (ADR-019 section 4.2). Its lines are not about a run, so
    they carry no tag."""

    def say(line: str) -> None:
        print(f"flutter setup: {line}", flush=True)

    try:
        flutter_env.setup(settings, args.refresh, say)
    except flutter_env.SetupError as exc:
        print(f"refused: {exc}", file=sys.stderr)
        return EXIT_REFUSED
    return EXIT_OK


def _exit_on_sigterm(_signum: int, _frame: FrameType | None) -> None:
    raise SystemExit(EXIT_OK)


def _dispatch(args: argparse.Namespace) -> int:
    if args.cmd == "graph":
        print(graph.export_mermaid(), end="")
        return EXIT_OK
    settings = config.Settings.from_env()
    global _tag
    _tag = LIVE_TAG if settings.mode == "live" else TAG
    if args.cmd == "settings":
        for name, value in config.model_settings_view(settings).items():
            shown = json.dumps(value) if isinstance(value, bool) else value
            print(f"{name}: {shown}", flush=True)
        return EXIT_OK
    if args.cmd == "flutter":
        return _flutter(settings, args)
    if args.cmd == "eval":
        _eval(settings, args)  # each arm opens its own engine on the set's data folder
        return EXIT_OK
    if args.cmd == "run" and args.auto_approve and settings.mode != "scripted":
        raise _UsageError("--auto-approve is allowed only in scripted mode")
    engine = runner.Engine(settings)
    close_seconds: float | None = 30.0
    try:
        if args.cmd == "run":
            run_id = engine.start(args.idea, criteria=_criteria_file(args.criteria_file))
            where = (
                f"scenario {settings.scenario}"
                if settings.mode == "scripted"
                else f"server {config.current_model_server(settings)[0].server}"
            )
            _say(f"run {run_id}: started ({where})")
            view = (
                runner.auto_approve(engine, run_id, AUTO_BY)
                if args.auto_approve
                else engine.view(run_id)
            )
            _report(view)
        elif args.cmd == "answer":
            _report(engine.answer(args.run_id, args.kind, _answer_of(args), CLI_BY))
        elif args.cmd == "resume":
            _report(engine.resume(args.run_id))
        elif args.cmd == "runs":
            for s in engine.runs():
                _say(f"{s.run_id} {s.status} {s.stop_reason or ''}".rstrip())
        elif args.cmd == "show":
            _show(engine, args.run_id)
        elif args.cmd == "ideas":
            _ideas(engine, args)
        elif args.cmd == "rules":
            _rules(engine, args.status)
        elif args.cmd == "rule":
            _rule(engine, args)
        elif args.cmd == "serve":
            token = api.load_or_create_token(
                settings.token_path, os.environ.get("FACTORY_API_TOKEN")
            )
            app = api.create_app(
                engine,
                engine.record,
                token,
                graph.graph_description(),
                mode=settings.mode,
                ideas=engine.ideas,
            )
            port = args.port if args.port is not None else settings.api_port
            _say(f"serving the local API on 127.0.0.1:{port}")
            # uvicorn handles SIGTERM itself, then raises it again once it has stopped; this
            # handler turns that into a normal exit, so `engine.close` below runs.
            close_seconds = SERVE_CLOSE_SECONDS
            signal.signal(signal.SIGTERM, _exit_on_sigterm)
            api.serve(app, "127.0.0.1", port)
        return EXIT_OK
    finally:
        engine.close(close_seconds)


def main(argv: list[str] | None = None) -> int:
    parser = _parser()
    try:
        args = parser.parse_args(argv)
    except SystemExit as exc:
        return exc.code if isinstance(exc.code, int) else EXIT_USAGE
    try:
        return _dispatch(args)
    except (
        eval_c.SetRefusedError,
        eval_cases.CasesError,
        eval_b.SetRefusedError,
        eval_b_cases.CasesError,
        eval_a.SetRefusedError,
        eval_a_cases.CasesError,
        eval_d.SetRefusedError,
        eval_d.CasesError,
    ) as exc:
        print(f"{_tag} refused: {exc}", file=sys.stderr)
        return EXIT_REFUSED
    except (_UsageError, ValueError) as exc:
        print(f"{_tag} usage: {exc}", file=sys.stderr)
        return EXIT_USAGE
    except RuleNotFoundError:
        print("refused: rule not found", file=sys.stderr)
        return EXIT_RULE
    except RuleStateError:
        print("refused: rule state: the decision is not allowed from its status", file=sys.stderr)
        return EXIT_RULE
    except InvalidRuleError as exc:
        print(f"refused: invalid rule: {', '.join(exc.fields)}", file=sys.stderr)
        return EXIT_RULE
    except IdeasOffError:
        print(f"{_tag} refused: ideas from the phone are off", file=sys.stderr)
        return EXIT_REFUSED
    except PollBusyError:
        print(f"{_tag} refused: poll busy: another poll is running", file=sys.stderr)
        return EXIT_REFUSED
    except IdeaNotFoundError:
        print(f"{_tag} refused: idea not found", file=sys.stderr)
        return EXIT_REFUSED
    except IdeaNotStartableError:
        print(f"{_tag} refused: idea already started or not pulled", file=sys.stderr)
        return EXIT_REFUSED
    except InvalidAnswerError as exc:
        print(f"{_tag} refused: invalid answer: {', '.join(exc.fields)}", file=sys.stderr)
        return EXIT_REFUSED
    except (
        RunNotFoundError,
        RunNotWaitingError,
        RunBusyError,
        NotApprovedError,
        LayoutError,
    ) as exc:
        print(f"{_tag} refused: {type(exc).__name__}: {exc}", file=sys.stderr)
        return EXIT_REFUSED


if __name__ == "__main__":
    sys.exit(main())
