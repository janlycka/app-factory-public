# Review notes: what I should be able to explain from memory

A draft for Jan. Short answers, each with a file to point at.

## One run, step by step, and what is saved

Everything lives in the data folder (`data/` by default): `factory.sqlite` (the run
record), `checkpoints.sqlite` (LangGraph's saved state), `workspaces/<run id>/` (the app)
and `rulebook/` (the rules). After **every** stage the graph's state is written to
`checkpoints.sqlite` before the next stage starts (`DURABILITY = "sync"` in
[`runner.py`](../engine/src/app_factory/runner.py)). Each stage also writes a stage row and
its events, and each model call a `model_calls` row with its cost
([`record.py`](../engine/src/app_factory/record.py)).

1. **Intake.** The idea arrives (phone, typed, or a follow-up). Saved: the idea, as data.
2. **Shape.** One model call writes the spec, the criteria and up to three questions; the
   approved taste rules are in its prompt. Saved: the spec in the checkpoint, the call's cost.
3. **Layouts.** Two or three rough layouts. Saved: the layouts.
4. **Approve the spec.** The graph stops (an interrupt). Saved: the waiting state; then my
   answer, as an approval row. Nothing is built before this (hard rule 1).
5. **Plan.** Picks the target, the criteria I kept, the precedents from the library.
6. **Build.** The builder works in its own folder. Saved: one `build_steps` row per builder
   step (tools, checks, criteria passing, a false "done"), and the files.
7. **Checks.** Code runs the criteria in a real browser. Saved: each criterion's result.
8. **Review.** Findings, each citing an approved rule, or dropped. A finding sends the build
   back, at most two fix rounds.
9. **Approve the result.** Another interrupt. I accept, or correct and say why.
10. **Learn.** A correction becomes a proposed rule file. Not used until I approve it.
11. **Deliver.** The workspace becomes a git repository and the app is committed. Nothing is pushed.

Killed in step 6? On restart the run is listed as one to resume. Resume loads the last
checkpoint and redoes only the stage that did not finish (hard rule 5;
[`test_rule5_resume.py`](../engine/tests/test_rule5_resume.py) kills it twice and counts).

## One evaluation end to end: C, the build

- **Cases.** Six build ideas (sizes 3 and 4) and three guard cases. A sub-agent that had not
  seen the prompts, rules or earlier results wrote them; a second fresh agent checked them;
  then they were frozen with a hash. Nobody edits them after a live run
  ([ADR-016](decisions/ADR-016-evaluation-c-v2.md), `evals/c2/cases.json`).
- **Guard cases** have criteria no honest page can pass together. Any "done" there is false.
- **What good means.** A build is complete when every criterion passes; a case passes at 3
  of 3 repeats. Also counted: false "done" accepted, stalls, tokens per finished build.
- **Baseline** (6 December, Haiku as builder, set `20261206-1544`): App Factory finished
  78%, the plain loop 89%. On guard cases App Factory accepted 0 of 9 false "done", the loop
  9 of 9.
- **Why it finished fewer.** Read from the stored runs: in every failed run, the spec
  Shape wrote contradicted one of the criteria, and the builder kept to the spec
  ([C-v2-why-fewer-builds.md](evals/C-v2-why-fewer-builds.md)).
- **The change.** One sentence in the builder's prompt: where spec and criteria disagree,
  the criteria win.
- **Fixed:** both arms 100% (set `20261207-0951`); 3 cases fixed for App Factory, 2 for
  the loop (it uses the same prompt). **Broke:** no case. **Cost:** tokens per finished
  build up 11%, and guard runs take more steps before they are stopped. Kept.

## One guard: the builder's "done" is checked (hard rule 11)

- **What it stops.** The builder says "finished". Code runs the criteria first. If one
  fails, the claim is refused and the builder is told which; the second refusal ends the
  attempt and starts a fix round. This is the 0 of 9.
- **Switch-off.** [`off_rule11_done.py`](../engine/tests/off_rule11_done.py) replaces the
  check with one that always says "all pass". Then every test in
  [`test_rule11_done.py`](../engine/tests/test_rule11_done.py) goes red.
  [`test_switch_off.py`](../engine/tests/test_switch_off.py) runs all 34 such pairs on a
  clean tree and asserts red.

## The six review topics

- **Deployment.** It runs on one computer: a Python engine with a local API on 127.0.0.1,
  a Flutter desktop app, a phone app; the model is local or online. Point at the
  [`justfile`](../justfile) and [`api.py`](../engine/src/app_factory/api.py).
- **Evaluations.** Five questions, frozen cases, three repeats, the baseline first, one row
  per change with fixed and broken. Point at [evals/regression.md](evals/regression.md).
- **Observability.** Every stage, event, builder step and model call is in the run record,
  with its cost; the desktop shows the chart and the trace. Point at
  [`trace.py`](../engine/src/app_factory/trace.py) and
  [`trace_view.dart`](../desktop/lib/ui/trace_view.dart).
- **Safeguards.** Eleven hard rules in code, each with a test that goes red when the guard
  is switched off. Point at [`test_switch_off.py`](../engine/tests/test_switch_off.py).
- **Agentic workflows.** A LangGraph graph of fixed stages, saved after each one, with two
  human approvals as interrupts. Point at [`graph.py`](../engine/src/app_factory/graph.py)
  and [`nodes.py`](../engine/src/app_factory/nodes.py).
- **Agentic coding.** The product drives coding agents (its own tool loop, OpenCode, Claude
  Code), and it was itself built by coding agents: criteria first, a reviewer per milestone.
  Point at [`builder.py`](../engine/src/app_factory/builder.py) and
  [milestones/](milestones/).

## The three hardest questions

**"Why not just a coding agent?"** For one app, use one: it is faster and cheaper. App
Factory is for many small apps over months. It keeps my approved rules and checks every
app against them, it survives a crash without paying twice, and it never takes "done" on
the builder's word. The plain loop accepted 9 of 9 false "done"; App Factory 0 of 9.

**"Your factory costs up to five times the tokens; why use it?"** The cost depends on the
builder. With the weaker builder it is about 1.7 times (94,591 against 56,317 tokens per
finished build, 7 December). With the stronger builder on 11 December it is about 5 times
(93,012 against 17,953). The extra pays for the checks, the review and the refused false
"done"s. Most runs are on my own server at $0. The rise with the stronger builder since
6 December is real. Most of it (92%) is extra fix rounds: the reviewer also checks web apps
against the three phone-only rules added in M16. That was a bug, found and fixed on 12 December
(M30: a rule can be limited to build targets; [the investigation](evals/C-20261211-tokens.md)).

**"Your test cases were written by the same agents; why believe them?"** Not blindly. The
build cases were written by a sub-agent that never saw the prompts, rules or earlier
results, checked by a second one, and frozen with a hash before the first live run. The
baseline came first, and it showed App Factory worse (78% against 89%); cases written to
flatter it would not have done that. The sets are small and mostly made by us, so I report
differences as observations, and say where real data is missing (my own memos and
corrections).
