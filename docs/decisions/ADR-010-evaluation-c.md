# ADR-010: Evaluation C, the build (harness, metrics, pass rules)

- **Status:** accepted, 5 December night, after a fresh read-only review (eleven findings,
  folded in; see "Review" at the end). Metrics and pass rules here are **declared before
  the first paid run** (brief 9, shared rules) and are not changed after it without a new
  decision.
- **Brief:** section 9 (shared rules; C; extra numbers), 13, 14 (M6).
- **Builds on:** ADR-009 (criteria, probe, `build_steps`, guard, done check), ADR-002
  (caps, record), ADR-005 (built-in builder, `web-small`).
- **Jan, 5 December:** live runs tonight only on his own server from `.env` (booked $0);
  no paid vendor.

## 1. Question

Does a build finish, stay on course and recover? Measured on fixed ideas with fixed
criteria, the engine against a simple agent loop with the same builder and model.

## 2. Cases

- `evals/c/cases.json` (repository root): `{"version": 1, "cases": [...]}`. A case: `id`,
  `size` (1, 2, 3), `idea` (plain text, invented, no private material), `criteria` (2–8,
  validated by `criteria.validate_fixed`; ids set by code).
- Nine cases, three per size: **1** one screen, one function; **2** several functions
  with state; **3** several views with saved data (localStorage). The ideas name the
  element ids their criteria use.
- **Frozen** by `evals/c/cases.lock`: sha256 of the canonical JSON
  (`json.dumps(obj, sort_keys=True, separators=(",", ":"))`). `factory eval c freeze`
  writes it; every run refuses a file whose hash differs.
- v1 is drafted and frozen by the planner on Jan's behalf (question 46). If Jan replaces
  them, v2's baseline runs **on the same engine commit** as v1's, so it is still "before
  any tuning". Every set records the engine commit (`git rev-parse HEAD`, and whether the
  tree is clean).

## 3. Arms

Both arms use the same live model provider, the same `BuiltinBuilder` code, the same probe
and `build_steps` rows, and **the same end measurement** (section 5).

- **`engine`**: `Engine.start(idea, criteria=case criteria)` in an evaluation data folder
  (section 4). The harness answers the spec approval itself, with every fixed criterion
  and `overrides: []` (never `runner.auto_approve`, which keeps proposed overrides), and
  the result approval with `accept`; `by: eval-c`. Everything else as a normal run (shape,
  plan, build with probe, guard and done check, checks, review, up to two fix rounds,
  deliver). Caps: the defaults.
- **`loop`**: no graph, no checkpoints, no review, no fix rounds. The harness creates a run
  row with the default caps, then does what `nodes.build` does for one stage: `stage_started
  ("build", 0)`, `record.sink(run, "build", 0, attempt)`, and wires `run_check` (the
  `WebChecker` with the criteria), `on_tool`, `on_step` and `on_refused` exactly as
  `nodes.build` does, then `stage_finished`. So `Record.usage` counts its seconds and the
  caps (time, cost) apply through the sink. The builder is `BuiltinBuilder(observe_guard=
  True, trust_done=True)` with spec `{"title": "App", "text": idea}`, the criteria and
  `max_builder_calls = 3 × caps.max_builder_calls` (60, the engine's most across its three
  rounds). A model failure at step 1 is retried up to `max_retries` (2) times like the
  engine's stage; still failing is a **harness error** (section 4), not a failed build.
- **The two builder modes are constructor flags, not request fields**, set only by the
  harness. `live_plugs()` and every scenario build `BuiltinBuilder()` with the defaults (a
  test pins it). Both modes still call `guard.check` and `builder.done_check` through their
  modules, so the `off_rule11_*` switch-offs stay meaningful:
  - `observe_guard=True`: after each step the builder records `guard.signals(trace, caps)`
    (every kind that fires, new in `guard.py`), never raises.
  - `trust_done=True`: the probe runs at a claim and the row records `false_done`, but the
    claim is accepted and `on_refused` is not called.

**Fairness, stated in every write-up:** the engine's builder gets shape's spec, the loop
the raw idea; engine cost includes shape and review calls, so builder-only figures are
reported too; the loop keeps one context for up to 60 calls, the engine starts each round
fresh; the engine refuses a false claim, the loop accepts it; cost is booked $0 on the
local server, so tokens are the cost measure; interventions per run are 0 by design (the
harness never corrects).

## 4. Runs

- **Data folder.** Each set uses its own folder `<data>/evals/c/<set-id>/` with its own
  record, workspaces and rulebook seeded fresh from the demo rulebook (only its approved
  rules), so runs never enter Jan's run list and the rules are pinned. The `.env` (model
  server) is the normal one.
- **Repeats:** 3 per case and arm. **A case passes at 3 of 3** complete runs; 1 or 2 of 3 is
  *flaky* (reported apart, never a regression by itself); 0 of 3 fails; fewer than 3 runs
  done is *incomplete*.
- **Smoke first:** one case per size, one repeat, both arms, as its own set (`kind:
  smoke`). The full set starts only if the smoke had no harness error. Smoke runs never
  count toward the baseline.
- **Errors.** A run's exception is recorded in its line and the set goes on. Provider
  failures (transient errors, deadlines, `cap:retries` on the first stage, a refused
  connection) are **harness errors**, not failed builds. Three harness errors in a row stop
  the set (a server that is down).
- **Stops:** each run has the engine's caps. The set has a wall-clock stop (`--hours`,
  default 8), and refuses to start unless `factory settings` says `local: true`, or
  `--spend-stop USD` is given (then it stops before a run when known cost + unknown calls
  × 0.50 reaches it).
- **Order:** sizes interleaved (1, 2, 3, then the next repeat); arms alternate per case.
- **Continue:** `--continue <set-id>` skips runs already in its `runs.jsonl`.
- **Results:** `<data>/evals/c/<set-id>/runs.jsonl` (keys in `eval_metrics.RUN_KEYS`),
  `summary.json` (keys in `eval_metrics.SUMMARY_KEYS`), and a write-up
  `docs/evals/C-<set-id>.md` (tables only: case ids, never idea or model text). `set-id` =
  `<YYYYMMDD-HHMM>-<kind>-<cases hash[:8]>`. Chromium processes a run leaves are reaped
  after it (the `FACTORY_TEST_MARK` method of `tests/proc.py`).

## 5. Metrics (per run; pure functions over the record and the end measurement)

**End measurement.** After every run, in both arms, the harness runs one full `WebChecker`
with the criteria on the final workspace (whatever state the run ended in: delivered,
stopped by a guard or a cap, or failed). It is the only source of `complete` and
`coverage`.

**Steps.** "Builder steps" are the `build_steps` rows of the run in order, counted across
rounds and attempts (`step_index` 1, 2, ...). Only rows with `probed = 1` and no failed
item named `criteria` (a probe that could not run) count for progress metrics.

| Metric | Definition |
| --- | --- |
| `complete` | every criterion item passes in the end measurement |
| `fixed_ok` | every fixed check passes in the end measurement (reported, not part of `complete`) |
| `coverage` | criteria passed / criteria, end measurement (fixed checks not counted) |
| `delivered` | engine: status `delivered`; loop: n/a |
| `end` | `delivered`, `stopped:<reason>`, `failed`, `done` (loop), `limit` (loop), `incomplete` |
| `fire_and_forget` | engine: `delivered and complete` (the harness gives no correction) |
| `calls`, `input_tokens`, `output_tokens`, `cost_usd`, `unknown_calls` | `model_calls`, all roles; and the same for `builder:` roles only (`builder_*`) |
| `peak_input_tokens` | largest `input_tokens` over `builder:` calls; None (n/a) when the server reported none |
| `seconds` | harness wall-clock of the run |
| `steps`, `rounds` | builder steps; build rounds |
| `tool_calls`, `tool_ok`, `tool_refused` | `tool_call` events of the run by outcome (valid arguments = `ok`) |
| `claims`, `false_claims` | rows with `tools == []` (a done claim); those with `false_done = 1` |
| `first_claim_false` | per attempt, whether its first claim was false (the fair comparison: later engine claims follow a refusal) |
| `check_before_done` | share of claims with a `criteria` run by the model earlier in the same attempt (rows' `checks`); `any_check_before_done` likewise for any check |
| `stalls` | maximal stretches of ≥ 3 consecutive counted rows in one attempt with no criterion id passing that had not passed before in the attempt, while some item fails. (3, not the guard's 6: this counts shorter stalls the guard tolerates.) |
| `backward` | events where a criterion id passes at a counted row and fails at a later one in the same attempt. Browser timeouts can cause false ones; the write-up says so. |
| `file_returns` | sum of rows' `backward` |
| `signals` | per guard kind, the first step index where it fired (engine: the stop; loop: observed); `loops` = the number of kinds that fired |
| `half_share` | passed/total of the last counted row at or before step index 30 (half of 60, both arms); 0 if none; runs that ended before step 30 are flagged `ended_early` |
| `files_by_step`, `lines_by_step` | rows' `files`, `lines` |
| `lines_growth` | lines at the last row − lines at the first writing row, and the ratio |
| `growth_without_progress` | lines added on writing rows that brought no new passing criterion |

Not computable from the record: the share of input tokens spent re-reading files (no path
is stored per call). Reported as n/a; a later round may add a path hash.
**Added 6 December (M6e):** each `tool_call` event of a read or write that ran carries
`path` (12 hex digits of the sha256 of the workspace-relative path) and, for a read,
`chars`. The run line gains `reads`, `rereads` (a read of a path read or written earlier
in the run), `reread_chars` and `reread_share` (`reread_chars / 4` over
`builder_input_tokens`, an estimate); the aggregate `reread_share_mean`. Sets recorded
before give None.

**Aggregates** per arm and size: runs, completion rate, case pass / flaky / fail /
incomplete counts, mean coverage, false-claim rate (`false_claims / claims`) and
first-claim-false rate, stalls, backward and loops per run, mean calls / tokens / seconds /
steps per **complete** run (and per run), tool validity, and *progress as a predictor*:
completion rate for `half_share >= 0.5` against `< 0.5` (`ended_early` apart).

**Noise.** Per case and arm, the spread (max − min) of `coverage` over its 3 repeats; the
arm's noise band is the mean spread. A difference between arms or rounds smaller than the
band is an **observation**, never a result.

## 6. Recovery (size-1 cases, `engine` arm, one repeat each; its own set, `kind: recovery`)

- **Tool fails:** the first checker call with `only == "criteria"` in the run raises once.
- **Model call times out:** a provider wrapper raises `ModelDeadlineError` on the builder's
  second call of round 0 (instant; a real one waits up to 180 s).
- **Killed mid-build:** the run in a subprocess (`factory run --criteria-file` in the
  set's data folder, spec answered by `factory answer ... --approve --no-overrides
  --criteria ...` from the harness), the process group killed (SIGKILL) once the record has
  the run's second `build_steps` row, then `factory resume`, then the result accepted.
  Leftover Chromium processes are reaped.

For each: `recovered` = reached the result approval or delivery; `complete` from the end
measurement; `extra` = its calls, tokens and seconds minus the min and max of the same
case's normal `engine` runs (may be negative); `start_over` = the injected run's cost up to
the injection plus the median normal run.

## 7. Not in this round

With and without the taste stage (question 47: the brief calls it the number for the demo;
it is the next round, on the same cases) and with and without precedents (needs M5b);
evaluation E's model matrix; the context-strategy comparison.

## 8. Regression table

`docs/evals/regression.md`: one row per round: date, set id, kind, engine commit, cases
hash, rulebook (demo, commit), prompt hash (sha256 of `prompts.py`), models (from
settings), change, arm, completion, case pass / flaky / fail, cases fixed / broken /
unchanged / flaky against the previous row, false-claim rate, stalls per run, tokens per
complete run, and a one-line reading within the noise band. The baseline is the first row.

## 9. Criteria (`docs/milestones/M6c.criteria.md`)

| # | Criterion | Test file |
| --- | --- | --- |
| E1 | Cases load, validate with `validate_fixed`, hash canonically; a changed file is refused against the lock; `freeze` writes the lock. | `test_m6c_e1_cases.py` |
| E2 | Metrics: each metric of section 5 on hand-made rows, calls, events and end measurements; aggregates, noise band, and the 3-of-3 / flaky / incomplete rule. | `test_m6c_e2_metrics.py` |
| E3 | `observe_guard` records every kind that fires and never raises; `trust_done` accepts a failing claim, records it, never calls `on_refused`; `live_plugs()` and every scenario use the defaults; `guard.signals` on hand-made traces. | `test_m6c_e3_builder_modes.py` |
| E4 | The harness on the scripted model (fake checker, scripted builder replies): both arms, the loop's stage rows, sink and callbacks, the end measurement, `runs.jsonl` / `summary.json` / write-up, smoke before full, harness errors recorded and three in a row stop, refusal of a non-local server without a spend stop, the wall-clock stop, `--continue`, interleaving, its own data folder. | `test_m6c_e4_harness.py` |
| E5 | Recovery on the scripted model: each injection, `recovered`, `extra`, `start_over`. | `test_m6c_e5_recovery.py` |
| E6 | Live (local server): smoke, the baseline set, the recovery set; write-ups and the regression table's first row committed. | `docs/evals/C-<set-id>.md` |

## 10. Task split (at most four builders, files do not overlap)

0. **Planner, on main:** this ADR; `evals/c/cases.json` and `.lock`; module skeletons
   with signatures, docstrings and the fixed key lists: `eval_cases.py`, `eval_metrics.py`
   (`RUN_KEYS`, `SUMMARY_KEYS`, `measure(...)`), `eval_c.py`, `eval_recovery.py`;
   `M6c.criteria.md`; questions 46–47. Gated commit.
1. **E-a, cases and metrics:** `eval_cases.py`, `eval_metrics.py`; E1, E2.
2. **E-b, builder modes and harness:** `builder.py` (flags), `guard.py` (`signals`),
   `eval_c.py`, `cli.py` (`factory eval c freeze|smoke|run|recovery|report`; `recovery`
   calls `eval_recovery.run_recovery`), `scenarios.py` if needed; E3, E4.
3. **E-c, recovery:** `eval_recovery.py`; E5 (uses `eval_c` and `eval_metrics` by their
   step-0 signatures; its own fakes in its test file).

Then the planner runs E6 live.

## Review (5 December night)

A fresh read-only reviewer found two blockers (the engine arm scored on a possibly stale
`checks` entry while the loop arm was measured separately; the loop arm had no stage rows,
so no time cap, no tool events and no rows) and nine should-fixes (observe mode hid later
loop kinds; ambiguous claim, half-budget, stall, backward, check-before-done and peak-token
definitions; missing extra numbers; fairness statements; modes as request fields could
leak into engine runs; recovery definitions; overnight robustness; unowned files and
unfixed key lists; regression-row fields and the noise band). All are folded in above.

## As built: builders E-a, E-b, E-c and the closing review (5 December, night)

Three builders in worktrees (cases and metrics; builder modes, harness and CLI; recovery),
merged gated. A fresh read-only reviewer ran the real modules together on the scripted
model (a smoke set through both arms; the tool and timeout injections through the real
`run_engine_arm`) and found no blocker. Fixed before E6:

1. The recovery set now uses `eval_c.data_settings` (default caps, the desktop's server
   file copied in, no ideas from the phone), and its kill child gets the default caps in
   its environment, so recovery runs on the same server and caps as the baseline.
2. `--continue` also checks the server file the set copied at its start.
3. A loop run that ends `failed` because its last builder call did not come back `ok` is a
   harness error (`provider:<outcome>`), as section 4 says.
4. A case whose every run was a harness error stays in the case table, `incomplete`.
5. The injected timeout carries the wrapped model's base URL, so it is booked as a real
   deadline on that server ($0 on a local one), not as unknown.
6. `eval c recovery` has no `--spend-stop` (it runs on a local server only); a non-local
   server is refused with exit 3.
7. A harness error's reason (e.g. `cap:retries:<Error>`) is kept in the recovery table.

Open: question 48 (the half-budget figure). Small gaps left as they are: the recovery
folder has no `set.json` (so `report` does not read it). The engine arm's `seconds`
include shape, review and the checks stage while the loop's are the build only: now a
line in the write-up's fairness list.
