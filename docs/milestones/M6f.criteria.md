# M6f criteria: re-judging an evaluation A set with another judge (question 55)

**Done when:** `factory eval a rejudge <source-set> --judge-model ID` scores the stored
Shape outputs of an existing A set with another judge, with no Shape call, in a set of its
own; Jan's labels for the source set apply to it unchanged; and the write-up and the
regression row say that only the judge changed. Jan, 6 December: try `gpt-6.2-sol` against
`gpt-6-luna` on set 20261205-1739 and keep the judge that agrees with his labels better.
Contract: ADR-012, section "Re-judging (M6f)". Offline tests (scripted judge).

| # | Criterion | Test file |
| --- | --- | --- |
| J1 | A re-judge set: its own folder `<YYYYMMDD-HHMM>-rejudge-<lock8>`, `kind: rejudge`, `source_set` and the judge in `set.json`; refused when the source set is missing, its cases lock differs from the case file's, the judge is of the light model's family, or the server is not local without `--spend-stop`; calibration with the new judge first (as `run_set`), then one judge call per measured source line on its stored output, the new line keeping the source's `case`, `arm`, `repeat` and `run_id` and replacing the judge's labels, questions and the scores built on them; a source line without a stored output becomes a harness error; no Shape call and no new record run for Shape. | `engine/tests/test_m6f_rejudge.py` |
| J2 | Jan's labels: `report` on a re-judge set reads `labels.json` from its own folder, else from its source set's, so one labelling compares both judges; the write-up states "re-judged: Shape outputs from set <source>; only the judge differs"; the regression row's reading says "judge change" and is never compared as a Shape result. | `engine/tests/test_m6f_rejudge.py` |
