# ADR-009: Criteria per spec, the loop and stall guard, the done check

- **Status:** accepted, 4 December evening, after a fresh read-only review (fourteen
  findings, all folded in; see "Review" at the end). Criteria:
  `docs/milestones/M6a.criteria.md`.
- **Brief:** hard rule 11 (section 8); section 7.2 (progress bar); section 9 C (criteria
  that code can check, recorded after every builder step; false-done, stalls, backward
  steps, loops); "Guards that the evaluations test"; section 13 must-have ("a build that
  loops or stalls is stopped").
- **Extends:** ADR-002 (graph, caps), ADR-005 (built-in builder, `web-small` checks).
  Everything there holds unless changed here.

## 0. What exists today (read 4 December)

- `builder.py` `BuiltinBuilder.build`: up to `max_builder_calls` (20) model calls per
  attempt; four tools; a reply with no tool calls is taken as **done**, on its word.
- `webcheck.py` runs in a subprocess (`checks_web.py`, 60 s timeout): five fixed checks
  (`check_names.CHECK_NAMES`: index-exists, page-opens, console-clean,
  no-external-requests, has-content) and the screenshots. `only=` runs one item.
- `nodes.review`: a failed check already causes a fix round (`needs_fix = findings or not
  checks.passed`), up to `MAX_FIX_ROUNDS`.
- `caps.Caps`: `max_steps`, `max_seconds`, `max_cost_usd`, `max_retries`,
  `max_builder_calls`; `from_dict` takes defaults for missing keys (old runs keep working).
- Record schema 5. Fifteen switch-off plugins.

## 1. Criteria: a small fixed language, not code

A criterion is **data** that `webcheck.py` interprets with Playwright. No criterion holds
JavaScript, a command line or a URL (hard rules 3 and 6). New module `criteria.py`
(pydantic, shared by engine, scripted model and evaluation C's case files):

```
Criterion = {
  id: "c01".."c20",           # set by code, never by the model
  says: str (<= 120 chars),   # plain words, shown to the user
  steps: [Action] (<= 8),     # optional set-up, run in order on a fresh page load
  expect: [Expectation] (1..4)
}
Action      = {fill: selector, value: str<=200} | {click: selector}
            | {press: selector, key: one of Enter, Tab, Escape, ArrowUp, ArrowDown}
            | {reload: true}                       # for "saved data" (localStorage)
Expectation = {visible: selector} | {absent: selector}
            | {text: selector, contains: str<=200} | {count: selector, equals: 0..100}
selector    = CSS selector, <= 200 chars; no `>>` chains, no `javascript:`, no Playwright
              engine prefixes (`text=`, `xpath=`, `id=` ...): plain CSS only. The checker
              always sends `css=` + selector to Playwright, so a selector starting with
              `//` or `..` is never read as XPath.
```

`CriterionProposal` (what a model sends) has **no `id` field** and refuses extra fields:
the model cannot even send an id.

- Each criterion runs on a **fresh page load** with a fresh browser context, so one
  cannot spoil another (except `reload`, which keeps the context's localStorage within
  that criterion).
- Per-action timeout 2 s; per-criterion 10 s. The subprocess timeout is sized from the
  count: `30 s + 10 s × criteria`, at most 150 s (12 criteria × 10 s would pass today's
  60 s). Written in As-built if live runs change it.
- Result per criterion: `{id, passed, detail}`. `detail` keeps `webcheck.py`'s existing
  promise, **never page text**: it names the first failing part by index and kind only,
  e.g. `step 2 click: timeout`, `expect 1 text: no match`, `expect 3 count: 4`. At most 60
  characters; `checks_web.py` cuts criterion details at 60 (fixed checks keep their 20).
- Criteria reach the checker process as **JSON on stdin**, never as arguments (today it
  gets only file paths as arguments).

**The fixed checks count as criteria too.** Progress = passed / total over the five fixed
checks plus the spec's criteria, so the total is never 0 and a spec without criteria still
has a done check.

## 2. Where criteria come from: shape, approved with the spec

- `ShapeReply.criteria: list[CriterionProposal]` (at most 12). Code validates each against
  section 1; invalid ones are dropped with a one-line reason (`spec.criteria_dropped`,
  shown at the approval), ids assigned `c01`... in order. Stored as `spec.criteria`.
- **Spec approval** shows them ("How the build is checked"), one row each, with a checkbox,
  checked by default. `SpecAnswer.criteria: list[str] | None`: required on approve when
  criteria are proposed (as `overrides` in ADR-006: an old client cannot accept criteria
  the user never saw), only proposed ids, no duplicates, else 422. The user can **remove**,
  not add or edit, in this version (question 43). Stored in `spec_approval.criteria`
  (the full accepted records).
- **Plan** copies `spec_approval.criteria` to `plan.criteria`. Build, checks and review read
  only `plan.criteria`. Hard rule 8's spirit: a model proposes, a person approves.
- An edited spec keeps the proposed criteria (same as overrides).
- **Fixed criteria for evaluation C.** Brief 9 C gives each case its own fixed criteria,
  so the engine and the simple agent loop are measured by the same stick, not by the
  model's own proposals. A run can be created with `criteria` (CLI
  `factory run --criteria-file case.json`; the evaluation passes them the same way). They
  are validated by `criteria.py`, ids set by code, and they **replace** shape's proposals
  (shape is still asked; its proposals are recorded, not used). The approval shows them
  the same way.
- Old runs: a missing `spec.criteria` / `spec_approval.criteria` / `plan.criteria` is `[]`.

## 3. Running criteria

- `CheckRequest` gains `criteria: list[dict]` and `only` may be `"criteria"` (run the five
  fixed checks except the screenshot, plus every criterion: the **progress probe**).
- `criteria` is **not** added to `CHECK_NAMES` (a full run loops over that list). A new
  tuple `check_names.TOOL_CHECK_NAMES = CHECK_NAMES + ("criteria",)` is what the
  `run_check` tool accepts.
- The **checks stage** (`nodes.checks`) passes `plan.criteria` in `CheckRequest`, runs
  everything; criterion results join `items` (names `criterion:c01` ...), so
  `checks.passed` is false when one fails, and the existing fix round path in
  `nodes.review` handles it with no new routing.
- The fix-round message is built in `builder.first_message` from the request.
  `BuildRequest` gains `criteria: list[dict]` (from `plan.criteria`) and
  `failed_checks: list[dict]` (the failed items of the last checks, fixed checks and
  criteria; today failed fixed checks are not passed to the builder either). The message
  lists them in a `_block("failing checks", ...)`, as data, next to the findings.
- The `run_check` tool stays a fixed list (rule 3), plus one new fixed name `criteria`
  (runs the probe). No tool takes a selector.

## 4. The progress probe, after every builder step

After each builder step **that wrote a file**, the builder calls the probe through
`req.run_check("criteria")` (engine side, not a model tool call) and gets
`passed/total` and the per-id results. Like the `run_check` tool, the probe calls
`models.check_budget(sink)` first (time and cost caps before a browser starts). Steps that wrote nothing reuse the last result
(no browser start). This gives brief 9 C's "recorded after every builder step".

Cost: one headless page load per criterion per writing step. With 12 criteria and a 2 s
average that is up to ~25 s per step; if live runs show it is too slow, the probe runs
every k-th writing step (As-built), never less often than at a done claim.

## 5. The guard (hard rule 11)

New module `guard.py`, pure functions over a `Trace` (the attempt's steps), no I/O, so it
is unit-tested on hand-made traces and used unchanged by evaluation C's metrics.

Per attempt, the builder keeps:

| Signal | Recorded as | Stops when |
| --- | --- | --- |
| **File back to an earlier state** | sha256 of each written file's content, per path, in order | the **second** time a path returns to a hash it had before its previous one (A→B→A→B→A, or A→B→A then A→C→A). The first return is a legitimate rollback: counted as a backward step (`build_steps.backward`), no stop. (There is no delete tool, so no "deleted and back".) |
| **Identical tool call repeated** | (name, canonical JSON of args) | the same call appears `repeat_limit` times (default 3) with **no write that changed a hash in between**, for every tool. Re-reading `app.js` or re-running `page-opens` after each real edit is normal and never counts. |
| **Same check, same error** | (check name, `detail`) of failed `run_check` results and probe failures | the same pair fails `repeat_limit` times with **no write that changed a hash in between** |
| **No new criterion passing** | the probe's set of passing ids, only on steps where the probe ran | `stall_steps` (default 6) probed steps pass without a criterion id passing that never passed before in this attempt. **Never while every criterion passes** (polishing, taste-only fix rounds, specs without criteria of their own): the done check covers that case. |

- New caps fields: `stall_steps: int = 6`, `repeat_limit: int = 3` (defaults through
  `Caps.from_dict`, so old runs get them).
- On a stop the builder raises `GuardStopError(kind, detail)`. It is a plain
  `Exception`, **not** an `EngineError` (like `CapReachedError`, `errors.py`), because
  `run_stage` sends every `EngineError` back to the same stage for a retry, and a retried
  attempt would loop again. `run_stage` gets its own `except GuardStopError` branch,
  before `EngineError`: attempt finished as `stopped`, `goto="stopped"`, `stop_reason`
  set. The guard is checked in `BuiltinBuilder.build` between steps, outside
  `_Session.run`, whose `except Exception` would otherwise turn it into a tool error.
- `stop_reason` is **fixed text** (`errors.py`: messages never carry model text, hard rule
  6's spirit): `loop: a file went back to an earlier state twice`, `loop: the same tool call
  3 times`, `loop: the same check failed 3 times with the same error`, `stall: 6 steps with
  no new criterion passing` (numbers from the caps). The detail (path, tool name, check
  name; escaped, at most 80 characters) goes only into the `guard_stop` event and
  `build_steps.guard`. State saved, reason shown (hard rule 4's path, `nodes.stopped`).
  Paid calls stay booked (rule 5).
- A guard stop is **final**, as a cap stop is today: `stopped` leads to END and a resume
  answers "has finished". No special path.
- Guard state is per attempt. A killed build restarts its attempt with an empty trace
  (the files on disk remain); written in As-built, and evaluation C's recovery test
  measures it.

## 6. The done check

When the model replies without tool calls ("finished"):

1. The builder runs the probe (always, even if nothing was written since the last one).
2. All pass → `status: done`.
3. Some fail → the claim is **refused**: a `HumanMessage` "Not done: these criteria fail:
   c03 (says ...; detail ...)", the loop goes on, and `false_done` is counted. This uses
   the attempt's remaining `max_builder_calls`.
4. The second refused claim in an attempt ends the attempt with `status: incomplete`
   (not a stop): build always goes on to checks (build status is free text), and review's
   failed criteria start a fix round as today. This keeps the done check from burning the
   whole step budget on arguing. In the last round (`MAX_FIX_ROUNDS`) failing criteria
   reach the result approval, shown failed, and the person decides.

The refusal message puts each criterion's `says` and `detail` inside a `_block`, as data.
The switch-off patches `builder.done_check` (a module function, called through the module,
LessonsLearned M1).

External builders (later): they return when they return; the checks stage's criteria
decide the same way. No external builder's "done" is trusted either.

## 7. Trace and events

- **Record schema 6:** table `build_steps(run_id, round, attempt, step, tool TEXT,
  check_name TEXT NULL, wrote INTEGER, backward INTEGER, passed INTEGER, total INTEGER,
  passing TEXT (json ids), files INTEGER, lines INTEGER, guard TEXT NULL, false_done
  INTEGER, PRIMARY KEY (run_id, round, attempt, step))`, written with `INSERT OR IGNORE`
  so a replay writes no second row. `check_name` answers brief 9 C's "did the named check
  run before done". Migration: one more `CREATE TABLE IF NOT EXISTS` in `_SCHEMA`,
  version 6; old runs kept. This is the raw data for
  evaluation C (false-done rate, stalls, backward steps, loops, LOC growth) and for the
  progress bar after a restart.
- Event `build_progress {round, step, passed, total}` after each probe;
  `guard_stop {kind, detail}` on a stop; `done_refused {failing: [ids]}`.
- `RunView` (`types.py`) gains `progress: {passed, total, round, step} | null` (latest
  row).

## 8. Desktop

- Run view: a progress bar during build, "Criteria: 7 of 11", from `build_progress` (and
  `RunView.progress` on open). Hidden outside build/checks.
- Spec screen: "How the build is checked": one row per criterion (`says`, steps and
  expectations as plain text), checkbox checked by default; Approve always sends
  `criteria`. Dropped proposals listed under it in grey with their reason.
- Result screen: criteria passed/failed with `detail`.
- A guard stop shows like a cap stop, with its reason.

## 9. Scripted mode

- `happy` proposes three valid criteria, plus one invalid (a `text=` selector), dropped by
  code. The scripted builder's page passes all three.
- `happy` keeps `ScriptedBuilder` (no guard, no done check). The new scenarios use
  `BuiltinBuilder` with the scripted model and a fake checker: `loop_file` (writes A, B, A,
  B, A), `loop_call` (same `read_file` three times, no write between), `loop_check`
  (`run_check page-opens` fails with the same detail three times), `stall` (writes that
  never pass a new criterion), `false_done` (claims done with one criterion failing, then
  fixes it), `false_done_twice` (ends `incomplete` → fix round).
- The fake checker (`plugs.TableChecker`) evaluates criteria without a browser. It does not
  know the step (`CheckRequest` has none): it counts its own probe calls, and its table
  maps probe call number → passing ids. Offline tests stay fast; one test runs the real
  `webcheck.py` on a fixture page (it already needs Playwright's Chromium, as today).

## 10. Switch-off (sixteen and seventeen)

- `off_rule11_guard`: `guard.check` returns "no stop" (the builder calls it as
  `guard.check`, through the module). Target `test_rule11_guard.py` (`loop_file`,
  `loop_call`, `loop_check`, `stall` each must stop) goes red.
- `off_rule11_done`: `builder.done_check` returns "all pass" (no probe at the claim).
  Target `test_rule11_done.py` (`false_done` must be refused) goes red.

## 11. Worst case

The probe and the guard make no model call; the done refusal uses calls inside
`max_builder_calls`. So 204 / 800 (M2.criteria B8) stand. Wall-clock: the probe adds time
inside `max_seconds`, which still caps the run.

## 12. Criteria (copied to `docs/milestones/M6a.criteria.md`)

| # | Criterion | Test file |
| --- | --- | --- |
| G1 | `criteria.py` accepts the language of section 1 and refuses everything else (JS, `>>`, engine prefixes, over-long fields, too many steps); ids are set by code. | `test_m6a_g1_language.py` |
| G2 | `webcheck.py` runs criteria on a fixture page: fill/click/press/reload, each expectation kind, fresh context per criterion, timeouts give `passed: false` with a detail, never a crash; criteria arrive on stdin; a `//` selector is not XPath; details carry no page text; the timeout grows with the count. | `test_m6a_g2_webcheck_criteria.py` |
| G3 | Shape proposes (no `id` accepted), code validates and drops with reasons; approve without `criteria` while some are proposed is 422; unknown or duplicate id 422; the accepted list reaches `plan.criteria`; criteria fixed at run creation replace the proposals; old checkpoints run. | `test_m6a_g3_spec_criteria.py` |
| G4 | The checks stage includes criteria; a failing criterion or fixed check causes a fix round whose message names it inside a data block. | `test_m6a_g4_checks_fix_round.py` |
| G5 | The guard: each of the four signals stops on its hand-made trace and does not stop on its near miss (one A→B→A rollback; three repeats with a changing write between; same error after a changing write; 5 probed steps without progress; any number of steps while all pass). | `test_m6a_g5_guard.py` |
| G6 | Builder + guard on scripted scenarios: `loop_file`, `loop_call`, `loop_check`, `stall` stop the run with the fixed reason shown, state saved, calls booked, no retry of the stage, resume refused. | `test_rule11_guard.py` |
| G7 | Done check: `false_done` is refused once and then finishes; `false_done_twice` ends `incomplete` and goes to a fix round. | `test_rule11_done.py` |
| G8 | Schema 6: `build_steps` rows after every step (one row per step after a replay), `build_progress` / `guard_stop` / `done_refused` events, `RunView.progress`; migration keeps old runs; new caps fields default for old runs. | `test_m6a_g8_trace.py` |
| G9 | Switch-offs `off_rule11_guard` and `off_rule11_done` turn their targets red; seventeen plugins. | `test_switch_off.py` |
| D16 | Desktop: progress bar, spec-screen criteria with checkboxes (always sends `criteria`), dropped list, result-screen criteria, guard stop reason. | `desktop/test/progress_bar_test.dart`, `approve_spec_test.dart`, `approve_result_test.dart` |
| G10 | Live, once, by Jan (`live`): one `web-small` build on the local server shows the bar moving and ends with all criteria passing. | `docs/spikes/M6a-live-criteria.md` |

## 13. Questions for Jan (43–45 in `docs/questions-for-jan.md`)

43. At the spec approval you can only **remove** criteria, not add or edit them.
    *Alternative:* a small editor (more desktop work, and code must validate your text).
44. A loop or stall **stops the run** (like a cap), as the brief says. *Alternative:* end
    only the attempt and let review start a fix round with the loop named.
45. Defaults `stall_steps = 6`, `repeat_limit = 3`, chosen before any live data; evaluation
    C may change them (brief section 9: one change at a time, with a rerun).

## 14. Task split (at most four builders, files do not overlap)

0. **Planner first, on main: the shared contract.** Every file two tasks would touch is
   changed here, once:
   - `criteria.py` complete (types, validation, `css=` prefix, G1) with its tests.
   - `check_names.TOOL_CHECK_NAMES`; `plugs.py`: `CheckRequest.criteria`,
     `BuildRequest.criteria` / `failed_checks`, `TableChecker` (interface and behaviour).
   - `errors.py`: `GuardStopError`; `nodes.run_stage`'s `except GuardStopError` branch
     (with a test); `nodes.checks` passes `plan.criteria`; `nodes.build` fills the two new
     `BuildRequest` fields.
   - `state.py`: `RunState` keys, `ShapeReply.criteria`, `SpecAnswer.criteria`;
     `types.py`: `RunView.progress`; `caps.py`: `stall_steps`, `repeat_limit`.
   - `record.py`: schema-6 DDL and version (writes come from C).
   - `guard.py`: `Trace`, `Step`, `check(trace, caps) -> Stop | None` signatures.
   - `docs/decisions/ADR-009-payloads.md`: one JSON example of each payload D reads
     (spec criteria with dropped list, `SpecAnswer`, `build_progress`, `guard_stop`,
     `done_refused`, `RunView.progress`, criterion results).
   Gated commit.
1. **A, checks:** `webcheck.py`, `checks_web.py`. G2, G4 (checks half).
2. **B, spec:** `nodes.py` shape / approve / plan only, `runner.py` answer check and
   run-creation criteria, `prompts.py` shape prompt, `cli.py` `--criteria-file`, a new
   `scenarios_spec.py` for shape replies (imported by `scenarios.py` in step 0). G3.
3. **C, builder and guard:** `builder.py` (probe, guard calls, done check, fix-round and
   refusal messages), `guard.py` bodies, `scenarios.py` (builder scenarios), `record.py`
   `build_steps` writes and events, the two switch-off plugins (the builder's messages
   live in `builder.py`; C does not touch `prompts.py`). G4 (builder half), G5–G9.
4. **D, desktop:** D16, against `ADR-009-payloads.md`.

Owners: `nodes.py` belongs to B after step 0 (C does not edit it); `scenarios.py` to C;
`prompts.py` to B. Merge order A, B, C, then D, `just check` after each.

## As built: step 0 (4 December night)

Choices made while writing the shared contract, where the sections above left room:

- `happy` keeps proposing **no** criteria, so every existing test's approval stays valid.
  Task B adds a scenario `criteria` (in `scenarios_spec.py`) that proposes three valid
  and one invalid criterion.
- `build_steps` columns are `tools` and `checks` (JSON lists of the step's tool names and
  of the checks it ran by `run_check`) instead of one `tool` / `check_name`, because a
  step may make several calls; plus `probed` (the probe ran in this step; only then a
  `build_progress` event) and `at`. Keys: `record.BUILD_STEP_KEYS`.
- The builder reports through two new `BuildRequest` callbacks the node wires:
  `on_step(row)` (row and event, `Record.add_build_step`) and `on_refused(ids)`
  (`done_refused` event). The `guard_stop` event is written by `run_stage`.
- A guard stop finishes its attempt as `failed` with error `GuardStopError` (stage
  outcomes stay `ok|failed|killed|capped`), then goes to `stopped`.
- `ShapeReply.criteria` is `list[dict[str, Any]]`, excluded from `model_dump`: one bad
  criterion object does not fail the reply, but a non-object item does (vendors' strict
  schemas need a `type` on every item, so `list[Any]` broke live Anthropic calls).
  `criteria.validate` reads at most 24 proposals and drops the rest with one line.
- `TableChecker` (in `plugs.py`) counts its own probe calls; a full check run uses the
  latest probe's entry. Fixed checks can be made to fail with `fail_fixed`.
- `nodes.plan_criteria(state)` is the one reader of `plan.criteria`; `nodes.checks` and
  `nodes.build` use it. Task B makes `plan` fill it.
- Payloads for the desktop: `docs/decisions/ADR-009-payloads.md`.

## As built: builders A, B, C, D and the closing review (5 December)

- **Order changed.** B (the spec side) was done by the planner on main before C started,
  because C's scenarios need criteria to flow from shape to `plan.criteria`. A and D ran
  in parallel, then C. Merges: D, A, C, each gated.
- **Checker (A).** An action uses the first matching element; `visible`/`absent`/`text`
  look at any match. If `page-opens` fails, every criterion is `not run`. Over 20
  criteria or unparsable stdin JSON: every criterion `invalid`. The subprocess timeout is
  `max(caller's, min(150, 30 + 10 × n))`, so 0–3 criteria keep 60 s.
- **Guard (C).** `loop:file` counts returns per path: A, B, A, B already stops (the second
  return). `loop:check` counts only the model's own `run_check` failures and is checked
  before `loop:call` (`STOP_KINDS` = file, check, call, stall). A step whose probe could
  not run never counts toward a stall. Malformed or unknown calls count as `unknown`, so
  model text never reaches a detail. `build_steps.guard` holds the kind only; the detail
  is in the `guard_stop` event.
- **Probe.** It runs after a step that **changed** a file (a write of identical content
  does not count), and at every done claim. A probe result is completed before use: a
  criterion with no item fails as `not run`, and a failed result with no failing item
  fails as `criteria` (review finding 3). A model's own `run_check criteria` is a tool
  call and does not update the progress row.
- **Done check.** The second refused claim ends the attempt `incomplete` without asking
  the guard. A failed model call after step 1 ends the attempt `failed` with no row.
- **Builder message.** A `<criteria>` block (`criteria.describe`: id, says, steps and
  expectations with selectors) is in the first message of every round when the plan has
  criteria (review finding 1). Fix rounds add a `<failing checks>` block.
- **Desktop (D).** Criterion items appear only in the result screen's criteria list, not
  twice. `total == 0` shows "Criteria: 0 of 0" with an empty bar.
- **Existing tests changed by M6a.** `test_m2_b1`, `b2`, `b6`: `repeat_limit` raised where
  repeats are not the subject, and a passing checker by default (the done check's
  refusals are tested in `test_rule11_done.py`). `test_rule3_checks`: the probe is the one
  check that runs; `off_rule3_checks` still turns all its tests red. `builtin` now
  proposes two criteria its page passes and its run test asserts the real probe.

## Review of the merged milestone (5 December)

A fresh read-only reviewer ran both switch-off pairs by hand (all red) and the offline
tests. Findings, all fixed except 7 (parked): (1) the builder never saw the criteria;
(2) the engine's own probes counted toward `loop:check`, so one re-check after a refused
claim stopped the run; (3) a failed checker with no items let a claim through; (4) no
test ran the real checker's probe through the builder; (5) one malformed proposal list
was unbounded; (6) a broken checker looked like a stall; (7) a model's `run_check
criteria` plus a write in one step launches the browser twice; (8) two differences with
no note (now above).

## Review (4 December evening)

A fresh read-only reviewer found three blockers (a guard stop would have been retried as an
`EngineError`; the stall signal fired on healthy, all-passing builds; the task split had
overlapping and unowned files) and eleven smaller points (repeat and rollback signals too
eager, model text in `stop_reason`, "resume" of a stopped run that cannot be resumed, no
fixed criteria for evaluation C, checker plumbing, builder messages, scenario plumbing and
a `loop_check` scenario, `build_steps` key and check name, last-round behaviour, no `id`
in proposals). All are folded into the sections above. The main claims were checked in
the code (`nodes.py` `run_stage`, `builder.py` `_Session.run`, `runner.py`
`_prepare_resume`, `checks_web.py` detail cut, `types.py` `RunView`).

## How to pick this up (for the next session)

1. Read this ADR, `docs/00-brief.md` sections 8, 9 C, 13, and ADR-005.
2. ~~Review, fold in, accept, criteria file, questions 43–45~~ done 4 December.
3. ~~Step 0~~ done 4 December night. Builders A–D in worktrees.
4. ~~Fresh reviewer on the merged result~~ done 5 December, findings fixed. Jan runs G10.
