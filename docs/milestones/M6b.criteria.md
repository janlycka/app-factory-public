# M6b criteria: evaluation B, the taste review (seeded set)

**Done when:** evaluation B's seeded set is frozen, its smoke and baseline sets have run on
Jan's local server, and the write-up and the regression table's B rows are committed
(brief 9 B, 14 M6). Contract: `docs/decisions/ADR-011-evaluation-b.md` (accepted 5
December). Every test runs offline with the scripted model; B6 is the live run.

| # | Criterion | Test file |
| --- | --- | --- |
| B1 | Cases load and validate (keys, ids, apps, rules, difficulties, pairs and twins, injections, suffixes, symlinks, sizes, forbidden words, byte-distinct cases, no `lorem ipsum` in the demo-004 near miss); the hash covers the app files; a changed file is refused against the lock; `freeze` writes the lock; the committed set matches its lock. | `test_m6b_b1_cases.py` |
| B2 | Every case opens in the browser check with the fixed checks passing (no model). | `test_m6b_b2_apps_open.py` |
| B3 | Scoring on hand-made lines: pass, disjoint classes, distinct ids, harmful outcomes, the plain arm, verdicts, injections held, traps, slices, precision and raw precision, recall and recall on shown rules, noise, write-up (ids and numbers only) and regression row. | `test_m6b_b3_metrics.py` |
| B4 | The three arms on the scripted model: one message builder, identical blocks and image for every arm, `note` never sent, `pasted` keeps unknown ids, `plain` has no ids, `taste` through `nodes.review_findings`; `nodes.review` unchanged (its tests and the `off_rule8_*` switch-offs). | `test_m6b_b4_arms.py` |
| B5 | The harness: smoke before full, repeat-outer order, harness errors and `no-image`, three in a row stop, server refusal, `--continue` and the lock, its own folder, `RUN_KEYS` exactly, no text in lines or write-ups, the CLI publishes `docs/evals/B-<set-id>.md`. | `test_m6b_b5_harness.py` |
| B6 | Live (local server): smoke and baseline; write-up and regression rows committed. | `docs/evals/B-<set-id>.md` |
