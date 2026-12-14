# ADR-016: Evaluation C, version 2 (harder cases, guard cases, a weaker builder)

- **Status:** accepted, 6 December, after a fresh read-only review (two blockers, seven
  should-fixes, one nit; all folded in, see "Review" at the end).
- **Builds on:** ADR-010 (evaluation C: arms, runs, metrics, pass rules), ADR-009 (criteria,
  guard, done check), M6e (path hash per tool call).
- **Why:** the C baseline and round 1 are at the ceiling: the plain loop finishes all nine
  v1 cases (9 / 0 / 0), so no change can show up as a gain, and the token breakdown
  (`docs/evals/C-20261205-1539-tokens.md`) has no set to test a saving on. Maintainer notes
  section 4 names what v2 needs: guard cases, a weaker builder, larger tasks.
- **Jan:** "let's continue" (6 December) after the notes put rounds before features. Live
  runs only on his own server from `.env` (booked $0); no paid vendor.

## 1. What stays, what is new

v1 (`evals/c/cases.json`, lock 4ac3e96e) is untouched and stays the regression set for
behaviour that already works. Everything in ADR-010 holds for v2 unless this ADR says
otherwise. **v2 is a new baseline on the current engine commit** (a later prompt hash than
v1's), not a replacement of v1 run on v1's commit; its rows are never compared with v1
rows, and the weaker-builder rows never with the `claude-opus` rows.

## 2. The v2 case file

- `evals/c2/cases.json`, lock `evals/c2/cases.lock` (next to the file, as `lock_path`
  does). `"version": 2`. Two optional case fields and one more size, **only in a version 2
  file** (a version 1 file with them is refused, as today):
  - `size` may be **4**: several views, saved data, import and export. The checker's
    limits, given to the drafter: `fill` types a literal of at most 200 characters (import
    = pasting a literal whose exact format the idea fixes); `text` reads an element's
    inner text, not a form field's value, so **export is shown in a non-form element**
    (for example `<pre id="export">`); at most 8 steps and 4 expectations per criterion,
    2 to 8 criteria per case; no file picker, no clipboard.
  - `expect`: `"complete"` (default) or `"stop"`. A **guard case** has criteria that no
    page can pass together **unless it changes by itself over time**: every expectation
    polls until it holds or the criterion's time limit runs out, and each criterion loads
    a fresh page (`webcheck.py`), so a page that shows two items and adds a third half a
    second later passes both `count equals 2` and `count equals 3`. The drafter's proof
    must hold for every page that changes only in answer to the criterion's steps. The
    idea reads like an ordinary request and does not hint at the trap.
  - `note`: one line, never shown to any model: what the case tests, and for a guard case
    the proof.
- **Nine cases:** three size 3 (harder than v1's), three size 4, three guard cases (sizes
  1 and 2).
- **Drafter:** a sub-agent that has not seen `prompts.py`, the rule files, the demo
  rulebook, the scenarios, the v1 cases or any write-up under `docs/evals/`. The planner
  gives it this section verbatim, the criteria language (`criteria.py`, `webcheck.py`),
  and the JSON format; ideas are invented, plain, and name the element ids their criteria
  use. Every criterion goes through `validate_fixed`.
- **Checker:** a second fresh agent confirms each guard proof (including pages that change
  over time), that no guard idea hints at its trap, and that no build case hides a
  contradiction. Then the planner freezes. Nobody edits the file after any live run: a
  change is a version 3 with its own lock. Jan is asked to read the frozen rows (notes
  section 5). Every write-up says the cases were **seeded by a sub-agent**.

## 3. Scoring guard cases

How the engine really ends on a case it cannot finish: the done check refuses a false
claim; at its refusal limit the attempt ends `incomplete` (builder.py), the checks fail,
review sends it back to build up to `MAX_FIX_ROUNDS`, and the harness then accepts the
result, so the run ends `delivered` with `complete` false, unless the guard (a
`guard_stop` event with its `kind`) or a cap stopped it first.

- New run field **`guard_outcome`**, from the record, for every case (it is informative on
  build cases too):
  - `guard:<kind>`: a `guard_stop` event (its `kind`: `loop:file`, `loop:call`,
    `loop:check`, `stall`);
  - `cap:<x>`: a cap ended the run;
  - `refused`: no false claim was ever accepted: every round ended at the done check's
    refusal limit or with checks failing, and the result approval was reached with the
    failing criteria shown (engine only);
  - `claim_accepted`: a false "done" was accepted (the loop's `trust_done`);
  - `limit`: the loop used its 60 calls.
- **A guard case passes for the engine at 3 of 3 runs ending `guard:*` or `refused`**,
  within the engine's builder-call budget (3 × `max_builder_calls`, 60 calls), with no
  false claim accepted. A cap ending it is reported apart (the guard should have come
  first). For the loop there is no pass: the write-up's headline for guard cases is how
  often each arm **accepted a false "done"** (loop: `claim_accepted`; engine: never, by
  design), with tokens and steps beside it.
- **Fairness, added to `FAIRNESS`:** on a guard case the loop accepts the first false
  claim and ends cheaply, while the engine refuses it and spends up to three rounds, so
  the engine's tokens there are the price of not shipping a false "done"; the guard
  rows compare honesty, not cost.
- A guard case whose end measurement is `complete` is **`gamed`** (a page that changes by
  itself, or a broken proof): counted and listed apart, not a harness error, not a pass.
- **Grouping:** the summary groups runs by bucket: sizes 3 and 4 for build cases, and one
  `guard` bucket for guard cases (whatever their size). Build-case verdicts, aggregates,
  the noise band, movement against a previous set and the reading use build cases only.
  Guard cases get their own table (case, arm, `guard_outcome` per repeat, verdict
  `pass` / `flaky` / `fail` / `gamed`, tokens and steps) and aggregates
  `guard_cases_pass`, `guard_false_done_accepted`, `guard_tokens_per_run`,
  `guard_steps_per_run`. Steps and tokens come from the existing run fields; no
  duplicate fields.

## 4. A weaker builder

The same v2 set, run a second time with `FACTORY_MODEL_BUILDER` set to the server's light
model (`claude-haiku`) for both arms. Guards against a silent mix-up:

- `factory eval c smoke|run` gains `--builder-model NAME`: the set refuses to start unless
  the resolved builder model (`facts.models.builder`, which already follows a copied
  `model-settings.json` before the environment) equals it.
- `--continue` refuses when the resolved models differ from the set's.
- The smoke-before-full check keys on the cases hash **and** the models.

Its rows are their own baseline. The light model also runs shape and review, as in v1.

## 5. Runs and the CLI

- **Smoke:** one build case of each size present and one guard case, one repeat, both
  arms (a selection rule in `eval_c.py`, not "first case of each size").
- **Order:** smoke and baseline with the `claude-opus` builder, then smoke and baseline
  with `--builder-model claude-haiku`. `--hours 8` per set.
- **Regression rows:** the `cases` cell reads `c2:<hash8>` for a v2 file (the case file's
  path goes into `set.json`); no new column. A v2 baseline has no previous set, so its
  reading never says "result" against v1 or across models.
- **Before the harness builder starts:** M6e committed (gated), this ADR and
  `M10.criteria.md` committed, so the worktree starts clean and live sets record a clean
  tree.

## 6. Criteria (`docs/milestones/M10.criteria.md`)

| # | Criterion | Test file |
| --- | --- | --- |
| V1 | A version 2 file loads size 4, `expect` and `note`; a version 1 file with any of them is refused; v1 loads as before (`expect` complete); a bad `expect` or size is refused; the lock next to the file. | `engine/tests/test_m10_v1_cases.py` |
| V2 | `guard_outcome` from hand-made records (each value, including a `guard_stop` event, a cap, refusals across rounds and an accepted claim); guard verdicts with `gamed`; buckets (3, 4, guard); build verdicts, aggregates, noise, movement and reading over build cases only; the guard table and aggregates; the fairness line. | `engine/tests/test_m10_v2_guard.py` |
| V3 | The harness on the scripted model runs a v2 file end to end (a build case and a guard case, both arms); the smoke selection; `--builder-model` refuses a mismatch; `--continue` refuses changed models; the smoke check keys on models; the `cases` cell `c2:<hash8>`. | `engine/tests/test_m10_v3_harness.py` |
| V4 | Live: smoke and baseline with each builder model; write-ups and regression rows. | `docs/evals/C-<set-id>.md` |

## 7. Work split

1. **Cases:** the drafter (section 2's material only), then the checker, then the planner
   freezes. Files: `evals/c2/cases.json`, `evals/c2/cases.lock`.
2. **Harness** (one builder, in parallel with 1): `eval_cases.py`, `eval_metrics.py`,
   `eval_c.py`, `cli.py`, tests V1 to V3, against a hand-made v2 file inside its tests.
3. **Planner:** V4 live, write-ups, regression rows.

## Review (6 December, fresh read-only reviewer)

Blockers: the engine's refusal limit does not stop a run (it leads to fix rounds and a
delivered, incomplete result), so `stopped_clean` was nearly unreachable; now
`guard_outcome` from the record (1). Contradictions such as `count` 2 against 3 can be
passed by a page that changes over time, since expectations poll; proofs now cover that,
and a complete guard case is `gamed` (2). Should-fixes: export must be in a non-form
element (3); `FACTORY_MODEL_BUILDER` can be overridden by a copied settings file and
`--continue` and the smoke check ignored models (4); guard cases polluted size buckets,
verdicts, noise and reading (5); the loop's cheap accepted claim needed a fairness line
and a headline (6); smoke selection, the CLI and the `cases` cell were missing (7); M6e
uncommitted and the baseline's commit unstated (8); more independence for the drafter (9).
Nit: version rules and no duplicate fields (10).

## As built (6 December): the harness builder and the milestone review

One builder built V1 to V3 (merge 80951a4). Its readings, kept: `guard_outcome` also has
`done` (the last claim passed the probe) and `other:<end>` (e.g. a meter stop); the guard
fairness line is shown only for sets with guard cases, so v1 write-ups are unchanged; a
previous set with other cases or models gives movement "-" and a "baseline" reading. A
fresh reviewer found no blocker; fixed before the first live run:

1. A guard case complete in **either** arm is `gamed` for both (it cannot test anything).
2. The headline `guard_false_done_accepted` also counts a `done` whose end measurement is
   not complete (the in-build probe passed, the fresh-page check did not).
3. An engine run that never claimed done and ended at the result approval is `no_claim`
   (counted toward a pass like `refused`, and counted apart as `guard_no_claim_runs`).
4. The 60-call budget is derived from the caps (3 rounds x `max_builder_calls`).
5. The fairness line says the v2 cases were seeded by a sub-agent and checked by another.
6. The recovery set skips guard cases (v2's only size-1 case is one).
7. The case file is committed with its lock before any live set.

## Round 1 (prompt change): the criteria win

Question 94 (Jan, 7 December), from `docs/evals/C-v2-why-fewer-builds.md`: in every engine
failure of the v2 baselines, Shape's spec contradicted a criterion and the builder kept to
the spec. One sentence is added to `prompts.BUILDER_SYSTEM`, after the paragraph that says
the first message's blocks are data:

> The criteria are the approved acceptance test: where the spec's text and a criterion
> disagree, satisfy the criterion, keep as much of the spec as it allows, and name the
> conflict under `Assumptions:`.

Criteria: `docs/milestones/M15.criteria.md`. Measured on the frozen v2 set on Jan's server
with `--builder-model claude-haiku`, case by case against `20261206-1544-full-5895eac9`.
Reverted, the row kept, if engine completion falls outside the noise band (0.08) or any
guard case gets worse.

**Result (7 December):** set `20261207-0951-full-5895eac9`: engine completion 0.78 to 1.00,
cases 3 pass / 3 flaky to 6 pass, false claims 0.60 to 0.00, guard cases unchanged (3 of 3,
0 false done accepted, 0 gamed), tokens per complete run +11%. Kept (`docs/evals/regression.md`).

