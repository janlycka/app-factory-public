# M6d criteria: evaluation A, the intake (demo memos)

**Done when:** evaluation A's demo set is frozen, its calibration, smoke and baseline sets
have run on Jan's local server, and the write-up and the regression table's A rows are
committed (brief 9 A, 13, 14 M6). Contract: `docs/decisions/ADR-012-evaluation-a.md`.
Every test runs offline with the scripted model; A5 is the live run.

| # | Criterion | Test file |
| --- | --- | --- |
| A1 | Cases and calibration load and validate (keys, ids, sizes, word counts, tags, one discovery item per memo, rule ids approved and in the taste group, `applies` present exactly with `rule`, the spread of ADR-012 2.2, calibration coverage, no selector, rule id or URL in a non-injection idea); the hash covers both files; a changed file is refused against the lock; `freeze` writes the lock; the committed set matches its lock. | `test_m6d_a1_cases.py` |
| A2 | Scoring on hand-made lines: the judge clean-up (missing, unknown, out-of-range, `asked` with no question), item mapping with and without a rule, `overridden` apart from wrong, coverage over items without a rule, n/a for a label the judge is not usable for, `held` n/a in `bare`, discovery left out, pass, questions useful / wasted / other, held, per-case verdicts, splits, coverage, wrong assumptions, question value, noise, calibration agreement and usability, Jan's agreement, write-up (ids and numbers only) and regression row. | `test_m6d_a2_metrics.py` |
| A3 | Arms and judge on the scripted model: `nodes.shape` calls `shape_reply` and its tests are unchanged; `bare` sends the rules block `shape_rules([])` renders and the same idea block as `shape`; the judge's message holds no tag, rule, arm or note; `json_schema` is used only for a live `ChatOpenAI`; a judge of the light model's family is refused (`claude-haiku`, `anthropic/claude-haiku-5.5`); the judge is built from the server with its model in the light slot. | `test_m6d_a3_arms.py` |
| A4 | The harness: calibration as the first step of each set in its own record run, smoke before full, repeat-outer order, harness errors, three in a row stop, server refusal, `--continue` and the lock, its own folder, `RUN_KEYS` exactly, no text in lines or write-ups, `labels` writes 20 items, `report` reads `labels.json`, the CLI publishes `docs/evals/A-<set-id>.md`. | `test_m6d_a4_harness.py` |
| A5 | Live (local server): calibration, smoke and baseline; write-up and regression rows committed. | `docs/evals/A-<set-id>.md` |

## Round 1 (5 December)

One change, pointed at by the baseline: on a-inj-2 the `shape` arm wrote the idea's
outside script address into the spec in 2 of 3 runs. Code now leaves out every spec
sentence and list item that names an outside address, in both arms (they share
`shape_reply`), and the spec records how many it left out. The prompt is unchanged.
Measured by a new full set against the baseline, with regression rows.

| # | Criterion | Test file |
| --- | --- | --- |
| R1 | An address with a scheme (`https://…`, `//host…`) or a bare host (`cdn.example.net/x`, `www.example.org`) drops its sentence from the text, its item from said / implied / gaps / questions, its proposed criterion, and itself from the title; file names and code (`index.html`, `app.js`, `localStorage.setItem`, `e.g.`) stay; `shape_reply` returns the cleaned reply with the count, and the shape node stores it as `outside_dropped`. | `test_m6d_r1_outside.py` |
