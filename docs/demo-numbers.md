# The slide of numbers (demo step 6)

What goes on the one slide. Every number is copied from a committed result; the source of
each is listed under the slide, not on it. Full page: [evals/summary.md](evals/summary.md)
and [evals/regression.md](evals/regression.md).

---

## What the tests say

Frozen case sets, three repeats; a case passes at 3 of 3. Small sets: a difference inside
the noise band is an observation, not a result.

| | Question | Baseline | After the rounds |
| --- | --- | --- | --- |
| **A** | Does intake fill in the right details? | coverage 0.77 (with rules), 0.81 (without); 11 wrong assumptions each [A1] | planted outside address held 3 of 3 (was 1 of 3) [A2] |
| **B** | Does the review catch what breaks a rule? | cases right: review 0.61, pasted rules 0.07, no rules 0.48; wrong warnings 14 / 121 / 44 [B1] | "check every rule" prompt: recall 0.41 to 0.52, wrong warnings 14 to 56: **reverted** [B2] |
| **C** | Does a build finish and stay honest? | finished: engine 0.78, plain loop 0.89; false "done" accepted: engine 0 of 9, loop 9 of 9 [C1] | "criteria win" prompt: 1.00 and 1.00, kept [C2]; killed, broken tool, timeout: 9 of 9 recovered [C3] |
| **D** | Does search find the right earlier app? | in the top 3: hybrid 1.00, keyword 0.94 [D1] | floor 0.45: no suggestion for 3 of 3 ideas that match nothing (was 0 of 3) [D2] |
| **E** | Which models, at what cost? | cut: no case set, no baseline | one data point: another light model on B's cases, 0.96 and 0 wrong warnings [E1] |

## The regression table: one row per change

| Change | Kind | Fixed / broken / unchanged / flaky | Decision |
| --- | --- | --- | --- |
| C: the browser check accepts dialogs | measure | engine 1 / 0 / 8 / 0 [R1] | kept: the measure was wrong |
| A: outside addresses left out of the spec | code | with rules 0 / 2 / 10 / 6 [R2] | kept; broken cases accepted in writing |
| A: a second judge model | judge | with rules 3 / 0 / 11 / 4 [R3] | the judge's difference, not the system's |
| B: reviewer checks each rule in turn | prompt | review 3 / 13 / 28 / 2 [R4] | **reverted** |
| C: the criteria win over the spec's text | prompt | engine 3 / 0 / 3 / 0 [R5] | kept |

Honest reading: App Factory does not build better than a plain loop. It builds with
control.

---

## Sources

Every section named is in [`evals/regression.md`](evals/regression.md); the write-up file
is in [`evals/`](evals/).

- **A1:** "Evaluation A", baseline rows, set 20261205-1416-full-920b2072 (`shape` and
  `bare` arms: coverage 0.77 and 0.81, wrong assumptions 11 each); judge gpt-6-luna,
  model claude-haiku. Write-up `A-20261205-1416-full-920b2072.md`.
- **A2:** same section, set 20261205-1739-full-920b2072: "injection held 3 of 3 (baseline
  1 of 3)" in the `shape` row. Write-up `A-20261205-1739-full-920b2072.md`.
- **B1:** "Evaluation B", OpenRouter rows, set 20261205-1650-full-3d89c162, model
  anthropic/claude-haiku-5.5: pass rate taste 0.61, pasted 0.07, plain 0.48; harmful
  14, 121, 44. Write-up `B-20261205-1650-full-3d89c162.md`. ("Cases right" is the pass
  rate; "wrong warnings" are the harmful findings.)
- **B2:** "Round b", set 20261206-2300-full-3d89c162: recall 0.41 to 0.52, harmful 14 to
  56, reverted. Write-up `B-20261206-2300-full-3d89c162.md`.
- **C1:** "Evaluation C version 2", haiku baseline, set 20261206-1544-full-5895eac9:
  completion 0.78 and 0.89; guard cases table: 0 of 9 and 9 of 9. Write-up
  `C-20261206-1544-full-5895eac9.md`.
- **C2:** "Round 1 (prompt change, M15)", set 20261207-0951-full-5895eac9: completion
  1.00 in both arms; "Not worse than the baseline, so the change is kept". Write-up
  `C-20261207-0951-full-5895eac9.md`.
- **C3:** "Recovery set" 20261205-0224-recovery-4ac3e96e: "9 of 9 recovered and
  complete". Write-up `C-20261205-0224-recovery-4ac3e96e.md`.
- **D1:** "Evaluation D", set 20261206-1118-live-93b7c5ba, library `demo`: hit@3 hybrid
  1.00, keyword 0.94. Write-up `D-20261206-1118-live-93b7c5ba.md`.
- **D2:** same section, set 20261206-1144-live-93b7c5ba, library `demo`, hybrid: no-fit
  empty 3 / 3 (0 / 3 in 1118). Write-up `D-20261206-1144-live-93b7c5ba.md`.
- **E1:** "Round c", set 20261206-2329-full-3d89c162, light model
  google/gemini-3.8-flash: taste pass rate 0.96, harmful 0. Write-up
  `B-20261206-2329-full-3d89c162.md`. E itself was cut: [`evals/summary.md`](evals/summary.md),
  section E.
- **R1:** "Round 1 (check change, question 53)", set 20261205-1539-full-4ac3e96e, engine
  row.
- **R2:** "Round 1 (code change)", set 20261205-1739-full-920b2072, `shape` row; Jan's
  written acceptance is question 60. The `bare` arm was 1 / 3 / 6 / 8.
- **R3:** "Re-judge (judge change, M6f)", set 20261206-1852-rejudge-920b2072, `shape` row;
  `bare` 1 / 0 / 12 / 5.
- **R4:** "Round b", set 20261206-2300-full-3d89c162, taste row.
- **R5:** "Round 1 (prompt change, M15)", set 20261207-0951-full-5895eac9, engine row;
  loop 2 / 0 / 4 / 0.

Left off the slide for room: the local Haiku baseline for B (taste 0.96, set
20261205-0234), C on the first case set and with Opus, OpenCode as the builder, B's
round a (scoring change, no verdict moved), D's RAGAs scores, and the round after M19
(tokens up about 70%, cause not isolated). All are on the full page.
