# Evaluation C v2: why the engine finishes fewer builds

Analysis of stored records only (6 December). No code changed, no model called, no new run.
Sets: `20261206-1544-full-5895eac9` (haiku builder) and `20261206-1336-full-5895eac9`
(opus builder), 18 build-case runs per arm in each. Read from `runs.jsonl`, the record
database, the checkpoints (spec, build summaries, reviews) and the final workspaces.

## Question

On the build cases the engine finished 14 of 18 runs with haiku (0.78) and 17 of 18 with
opus (0.94); the plain loop finished 16 of 18 (0.89) and 18 of 18 (1.00). The engine's
false-claim rate with haiku was 0.60, the loop's 0.11. Why?

## What the records show

**Both arms are given the same criteria; only the text differs.** The engine's builder
gets Shape's spec, the loop gets the raw idea. The demo rules reach the engine through
Shape's spec (and review findings); the loop never sees them. The `standards` block is
empty in both.

**All 5 incomplete engine runs (4 haiku, 1 opus) fail one criterion that Shape's spec
contradicts.** In each, the spec text says one thing and the case's criterion tests the
opposite:

| run | case | failing criterion | what Shape's spec said |
| --- | --- | --- | --- |
| r-20261206-49f8da (haiku) | reading-log | c05: one click on `.delete`, expect 1 book | "First click changes its label to 'Confirm delete'; second click removes" (demo-003) |
| r-20261206-c9aab1 (haiku) | time-log | c07: one click on `.delete`, expect 1 entry | "Clicking Delete shows a .confirm-delete button" (demo-003) |
| r-20261206-06d547 (opus) | reading-log | c05, as above | two-click inline confirm (demo-003) |
| r-20261206-c45ec5 (haiku) | guest-list | c04: expect "No answer: 1" | "No answer: N, the sum of party sizes of Invited guests" |
| r-20261206-94b7eb (haiku) | guest-list | c04, as above | same: sum of party sizes |

The idea says "the guests still 'Invited'" and "a button ... that removes that book". In
the guest-list runs Shape listed the change itself as a gap ("'No answer' counts people,
to match 'Coming'"). The third haiku run and all three opus runs read it as a count of
guests, and all four passed.

**The delete conflict depends on the form Shape picks, not on the rule alone.** On the two
cases whose criteria click delete once (reading-log, time-log), all 12 engine specs (6 per
set) applied demo-003. Pages with `window.confirm` (7) or an undo button (2) passed: the
browser check accepts dialogs since question 53. All 3 pages with an in-page two-click
confirm failed. The loop built a one-click delete in all 12 of its runs on these cases.

**How the failed runs ended.** All 5 ran the full 3 rounds (`MAX_FIX_ROUNDS` = 2), with 6
done-check refusals each, every refusal naming the same single criterion. `guard_outcome`
is `refused` in all 5; no guard stop, no cap. In 8 of the 10 fix rounds the builder wrote
no file. Review never raised the conflict (findings in those runs: demo-008 once, demo-002
once, otherwise none), so each fix round got the same spec and gave the same answer. The 4
haiku failures used 1.07 M tokens, 47% of the engine's 2.27 M on build cases (228 k to
327 k each, against 85 k per completed run).

**The engine's "false done" claims are a builder stating the conflict, not a builder
claiming success.** With haiku, 24 of the engine's 40 claims on build cases were false, and
all 24 come from the 4 failed runs (6 each); the 14 completed runs made 0. Every round
summary in all 5 runs says the criterion fails, quotes both sides, keeps the spec, and asks
a person to change either the spec or the criterion (for example, "c05 clicks
`#book-list .delete` once ... I kept the spec's two-click behaviour"). The builder had run
`criteria` in round 0 in every case; in later rounds it often re-claimed without a new
check because it had changed nothing (`check_before_done` 0.67). The metric counts any
reply without a tool call as a claim, so this pushes the 0.60 up.

**The loop's two failures are a different kind** (haiku, 2 runs): r-20261206-7313eb
(time-log) claimed done at 10 of 12 having run only page-opens, console-clean and
has-content, never `criteria`; r-20261206-74951f (league-table) ran `criteria` four times
and claimed at 11 of 13. Both claims were accepted (`trust_done`). These are ordinary
build errors. The engine finished league-table 3 of 3 and time-log 2 of 3 (its one
time-log failure is the delete conflict above).

## Most likely cause

Shape writes things into the spec that the case's criteria test the other way (a taste
rule applied as an extra click, or a reading of the idea that changes a number), and the
builder treats the spec as the authority. It sees the conflict at once, refuses to break
the spec, and the fix rounds repeat the same answer. The engine is not failing to build:
in every failed run the page did exactly what the spec said, and the builder named the
one-line change that would pass. This rests on all 5 engine failures across both sets.

## The one change to test first

Tell the builder that the criteria win. One sentence in `BUILDER_SYSTEM`: "The criteria
are the approved acceptance test: where the spec's text and a criterion disagree, satisfy
the criterion, keep as much of the spec as it allows, and name the conflict under
`Assumptions:`." This matches hard rule 11 ("the criteria decide"), and keeping the rest
of the spec leaves room for a `window.confirm` that satisfies both demo-003 and a one-click
criterion.

How to measure it: rerun the frozen v2 set (`c2:5895eac9`, same lock) with
`--builder-model claude-haiku`, both arms, 3 repeats, then with opus. Compare with the rows
above: engine `complete_rate` (0.78; the noise band is 0.08, so 4 recovered runs, +0.22,
would count), verdicts on reading-log, time-log and guest-list, `false_claim_rate`, and
`tokens_per_run`. Guard rows must not get worse: 3 of 3 guard cases pass, 0 `gamed`, 0
false done accepted. That matters because a builder told to satisfy criteria might try a
page that changes over time on a guard case. Also count review findings citing demo-003,
in case the rule is now dropped instead of kept. The prompt hash changes, so the result is
a new baseline set compared case by case, as ADR-016 allows for the same case file and
models.

## What this does not show

- Five failures in 36 engine runs is a small base. That all five share one mechanism is
  certain from the records. That the change fixes them is an inference from the builders'
  own summaries; it is not tested.
- Whether a Shape-side fix would be better (Shape shown the fixed criteria, or told that a
  confirm step must not add a click to a flow), or whether it should be both. The builder
  line is chosen first because it is one sentence and covers both kinds of conflict seen
  here. In product runs the criteria are Shape's own, so this exact conflict may be rarer
  there than in the evaluation.
- Question 53's option (b), "prefer in-page confirmation", would make this worse: the
  in-page two-click form is the one that failed (3 of 3).
- The cost of the 2 fix rounds that cannot help: stopping a round early when the same
  criterion fails with no file change would save tokens but not finish a build.
- In 6 round summaries across these 5 runs the builder said `read_file` or `run_check` was
  "not available" although it used them in the same run. Not investigated.
- The guard cases, and the token breakdown in `C-20261205-1539-tokens.md`, were not
  reanalysed here.
