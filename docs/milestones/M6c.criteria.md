# M6c criteria: evaluation C, the build

**Done when:** evaluation C's smoke, baseline and recovery sets have run on Jan's local
server, their write-ups and the regression table's first row are committed (brief 9 C,
13, 14 M6). Contract: `docs/decisions/ADR-010-evaluation-c.md` (accepted 5 December).
Every test runs offline with the scripted model; E6 is the live run.

| # | Criterion | Test file |
| --- | --- | --- |
| E1 | Cases load, validate with `validate_fixed`, hash canonically; a changed file is refused against the lock; `freeze` writes the lock. | `test_m6c_e1_cases.py` |
| E2 | Metrics: each metric of section 5 on hand-made rows, calls, events and end measurements; aggregates, noise band, and the 3-of-3 / flaky / incomplete rule. | `test_m6c_e2_metrics.py` |
| E3 | `observe_guard` records every kind that fires and never raises; `trust_done` accepts a failing claim, records it, never calls `on_refused`; `live_plugs()` and every scenario use the defaults; `guard.signals` on hand-made traces. | `test_m6c_e3_builder_modes.py` |
| E4 | The harness on the scripted model (fake checker, scripted builder replies): both arms, the loop's stage rows, sink and callbacks, the end measurement, `runs.jsonl` / `summary.json` / write-up, smoke before full, harness errors recorded and three in a row stop, refusal of a non-local server without a spend stop, the wall-clock stop, `--continue`, interleaving, its own data folder. | `test_m6c_e4_harness.py` |
| E5 | Recovery on the scripted model: each injection, `recovered`, `extra`, `start_over`. | `test_m6c_e5_recovery.py` |
| E6 | Live (local server): smoke, the baseline set, the recovery set; write-ups and the regression table's first row committed. | `docs/evals/C-<set-id>.md` |


## Round 1 (5 December, question 53)

One change, pointed at by the baseline: on s2-todo shape applied demo-003 as a browser
`confirm()`, the check dismissed it, and "Delete removes the task" failed in 2 of 3
engine runs. The check now accepts dialogs, as a person clicking OK would. Measured by a
new full set against the baseline, with a regression row.

| # | Criterion | Test file |
| --- | --- | --- |
| R1 | The browser check accepts a page's dialogs: a delete behind `confirm()` passes a criterion that deletes; an `alert` does not stall one. | `test_m6c_r1_dialogs.py` |
