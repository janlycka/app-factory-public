# M6a criteria: criteria per spec, loop and stall guard, done check (hard rule 11)

**Done when:** a build that loops or stalls is stopped with its reason shown, and the
builder's "finished" is never taken on its word (brief section 8 rule 11, section 13).
Contract: `docs/decisions/ADR-009-criteria-and-loop-guard.md` (accepted 4 December).
Every test runs offline with the scripted model; only G2 starts Playwright's Chromium, on
a fixture page.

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

## Review fixes (5 December)

| # | Criterion | Test file |
| --- | --- | --- |
| F1 | The builder's first message has a `<criteria>` block (ids, says, steps and expectations with selectors, escaped) in every round when the plan has criteria. | `test_m6a_g4_checks_fix_round.py` |
| F2 | The engine's own probes never count toward `loop:check`; after a refused claim, one `run_check` by the model is no stop; `loop:check` is checked before `loop:call`. | `test_m6a_g5_guard.py`, `test_rule11_guard.py` |
| F3 | A criterion the checker did not report fails as `not run`; a failed result with no items fails: a claim is never let through on trust. | `test_m6a_g8_trace.py` |
| F4 | The `builtin` run uses the real checker's probe with two criteria through the builder: probed rows all pass, no refusal, progress 7 of 7. | `test_m2_b7_builtin_run.py` |
| F5 | At most 24 proposals are read; the rest are one dropped line. | `test_m6a_g1_language.py` |
| F6 | A probe that could not run never counts toward a stall. | `test_m6a_g5_guard.py` |
