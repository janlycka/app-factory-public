# Regression table

One row per arm per set (brief section 9; ADR-010 section 8, ADR-011 section 8). A row
pins what shaped its score: engine commit, case-set hash, rulebook, prompt hash, models.
A difference smaller than the noise band is an observation, never a result. A change
that breaks a case that passed 3 of 3 is not merged unless Jan accepts it in writing.

## Evaluation C: the build

| date | set | kind | engine | cases | rulebook | prompt | models | change | arm | completion | pass / flaky / fail | fixed / broken / unchanged / flaky | false claims | stalls / run | tokens / complete run | reading |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| 2026-12-05 | 20261205-0110-full-4ac3e96e | full | 282a29fe (dirty) | 4ac3e96e | demo @ 282a29fe | 0ea6ff5e | builder: claude-opus, light: claude-haiku | - | engine | 0.93 | 8 / 1 / 0 | - | 0.29 | 0.00 | 50218.08 | baseline |
| 2026-12-05 | 20261205-0110-full-4ac3e96e | full | 282a29fe (dirty) | 4ac3e96e | demo @ 282a29fe | 0ea6ff5e | builder: claude-opus, light: claude-haiku | - | loop | 1.00 | 9 / 0 / 0 | - | 0.00 | 0.00 | 12166.67 | baseline |
| 2026-12-05 | 20261205-1539-full-4ac3e96e | full | cac7d94e (dirty) | 4ac3e96e | demo @ cac7d94e | 2e0eda15 | builder: claude-opus, light: claude-haiku | check change: the browser check accepts dialogs and records them (question 53) | engine | 1.00 | 9 / 0 / 0 | 1 / 0 / 8 / 0 | 0.00 | 0.00 | 44092.89 | check change: the measure is corrected, not the system; coverage +0.01 is inside the baseline's band 0.02 |
| 2026-12-05 | 20261205-1539-full-4ac3e96e | full | cac7d94e (dirty) | 4ac3e96e | demo @ cac7d94e | 2e0eda15 | builder: claude-opus, light: claude-haiku | check change: the browser check accepts dialogs and records them (question 53) | loop | 1.00 | 9 / 0 / 0 | 0 / 0 / 9 / 0 | 0.00 | 0.00 | 11586.85 | check change: no change |
| 2026-12-12 | 20261212-1246-full-4ac3e96e | full | d452fa4 | 4ac3e96e | demo @ d452fa4 | 36b9b424 | builder: claude-opus, light: claude-haiku | M30: phone-only rules left out of web runs (question 113) | engine | 1.00 | 9 / 0 / 0 | - | 0.03 | 0.00 | 50369.93 | completion unchanged; tokens +14% on 20261205-1539 (44093 to 50370), builder-only down (24257 to 19810); one more shape call since M22 (see below) |
| 2026-12-12 | 20261212-1246-full-4ac3e96e | full | d452fa4 | 4ac3e96e | demo @ d452fa4 | 36b9b424 | builder: claude-opus, light: claude-haiku | M30: phone-only rules left out of web runs (question 113) | loop | 1.00 | 9 / 0 / 0 | - | 0.00 | 0.00 | 11618.44 | unchanged (11587 to 11618) |

"dirty": the tree held untracked files at the time (an unrelated brief draft and the
`docs/evals/` write-ups being produced); every tracked file was at 282a29fe.
Write-up: `docs/evals/C-20261205-0110-full-4ac3e96e.md`.

**Round 1 (check change, question 53)**, set `20261205-1539-full-4ac3e96e` against the
baseline, both arms rerun as Jan asked (5 December):
1. Result: in the baseline, s2-todo's c04 "Delete removes the task" failed when the app asked `confirm()`, because the browser check dismissed the dialog, as no person would.
2. Change: the check accepts every dialog and records each one (kind, text, where) in its result; no model sees the record (`cac7d94`).
3. Rerun: same frozen cases (4ac3e96e), same server and models, 54 runs, no harness errors.
4. Effect: engine 8 / 1 / 0 became 9 / 0 / 0 (s2-todo fixed, nothing broken); false claims 0.29 became 0.00, because the builder's "done" was right and the check was wrong; the loop arm was unchanged at 9 / 0 / 0.
5. Reading: this corrects the measure, not the system, so it is not a gain for the engine. The prompt hash moved (0ea6ff5e to 2e0eda15) only because `prompts.py` gained evaluation A's and B's prompts, which C's stages do not use. Write-up: `docs/evals/C-20261205-1539-full-4ac3e96e.md`.

**Recovery set** `20261205-0224-recovery-4ac3e96e` (size-1 cases, engine arm, one repeat
each, against the baseline above; engine at 57e9b9c, whose review-node refactor keeps
behaviour, by its tests): 9 of 9 recovered and complete (tool failure, model timeout,
process killed mid-build and resumed); the extra cost against the cheapest normal run
ranged from -16,037 to +9,576 tokens, inside the baseline's own spread. Write-up:
`docs/evals/C-20261205-0224-recovery-4ac3e96e.md`.

**After M30 (12 December, question 113), version 1 cases.** Set `20261212-1246-full-4ac3e96e`:
54 runs, no harness errors, clean tree, engine commit d452fa4, $0 (Jan's server). Started
on the version 1 cases by mistake (the run was meant for version 2; that set follows in
the version 2 section) and kept as a row. Engine: 9 of 9 cases pass, one false done claim
of 27 runs (size 3), refused. Reading (judgement): the version 1 apps rarely met the
phone-only rules, so this set does not test M30; the engine's tokens rose 14% while its
builder's fell, which fits the second shape call (M22's chart) seen in the version 2 set
below, but the split per stage was not measured here (`tools/c_tokens.py` needs the
`expect` field, which 5 December's runs lack). Write-up:
`docs/evals/C-20261212-1246-full-4ac3e96e.md`.

## Evaluation C version 2 (ADR-016, M10)

Cases `evals/c2/cases.json` (lock 5895eac9): six build cases (sizes 3 and 4) and three
guard cases, seeded by a sub-agent and checked by another. Each builder model is its own
baseline: the opus rows and the haiku rows are never compared with each other, nor with
the version 1 rows above. Build-case figures only; guard cases below.

| date | set | kind | engine | cases | rulebook | prompt | models | change | arm | completion | pass / flaky / fail | fixed / broken / unchanged / flaky | false claims | stalls / run | tokens / complete run | reading |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| 2026-12-06 | 20261206-1336-full-5895eac9 | full | 0ee3b486 | c2:5895eac9 | demo @ 0ee3b486 | a52934aa | builder: claude-opus, light: claude-haiku | - | engine | 0.94 | 5 / 1 / 0 | - | 0.23 | 0.00 | 54611.41 | baseline (opus) |
| 2026-12-06 | 20261206-1336-full-5895eac9 | full | 0ee3b486 | c2:5895eac9 | demo @ 0ee3b486 | a52934aa | builder: claude-opus, light: claude-haiku | - | loop | 1.00 | 6 / 0 / 0 | - | 0.00 | 0.00 | 19537.28 | baseline (opus) |

| date | set | kind | engine | cases | rulebook | prompt | models | change | arm | completion | pass / flaky / fail | fixed / broken / unchanged / flaky | false claims | stalls / run | tokens / complete run | reading |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| 2026-12-06 | 20261206-1544-full-5895eac9 | full | c9e62f01 | c2:5895eac9 | demo @ c9e62f01 | a52934aa | builder: claude-haiku, light: claude-haiku | - | engine | 0.78 | 3 / 3 / 0 | - | 0.60 | 0.11 | 85468.50 | baseline (haiku) |
| 2026-12-06 | 20261206-1544-full-5895eac9 | full | c9e62f01 | c2:5895eac9 | demo @ c9e62f01 | a52934aa | builder: claude-haiku, light: claude-haiku | - | loop | 0.89 | 4 / 2 / 0 | - | 0.11 | 0.00 | 38902.50 | baseline (haiku) |

Guard cases (3 cases x 3 repeats per arm; headline: a false "done" accepted):

| set | builder | engine: passes / false done accepted | loop: false done accepted | engine tokens / run | loop tokens / run |
| --- | --- | --- | --- | --- | --- |
| 20261206-1336-full-5895eac9 | claude-opus | 3 of 3 / 0 of 9 (all `refused`) | 9 of 9 | 101315 | 14990 |
| 20261206-1544-full-5895eac9 | claude-haiku | 3 of 3 / 0 of 9 (6 `refused`, 3 stopped by the guard: 2 `stall`, 1 `loop:check`) | 9 of 9 | 185585 | 80276 |

Noise bands (mean coverage spread): opus engine 0.03, loop 0.00; haiku engine 0.08, loop
0.09. No harness errors in either set; both on a clean tree. The opus set's engine commit
is 0ee3b48 (later commits before c9e62f0 touched only evaluation A and docs, not C's
stages; same prompt hash). During part of the opus set the engine's test suite ran on the
same machine, which may have slowed the browser checks (seconds only). Readings, as
observations within each baseline: with opus both arms are near the ceiling; with haiku the
engine finishes fewer build runs than the loop (0.78 against 0.89) and its builder claims
done falsely more often (0.60), which the done check catches but which costs rounds.
Write-ups: `docs/evals/C-20261206-1336-full-5895eac9.md`,
`docs/evals/C-20261206-1544-full-5895eac9.md` (smoke sets `20261206-1315-smoke-5895eac9`,
`20261206-1523-smoke-5895eac9`).

**Round 1 (prompt change, M15; 7 December): the criteria win over the spec's text.** One
sentence in `BUILDER_SYSTEM` (ADR-016 "Round 1"), question 94. Same frozen cases, same
server, Haiku builder, against `20261206-1544-full-5895eac9`; $0 (Jan's server).

| date | set | kind | engine | cases | rulebook | prompt | models | change | arm | completion | pass / flaky / fail | fixed / broken / unchanged / flaky | false claims | stalls / run | tokens / complete run | reading |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| 2026-12-07 | 20261207-0951-full-5895eac9 | full | e446b5d | c2:5895eac9 | demo @ e446b5d | 15cf6822 | builder: claude-haiku, light: claude-haiku | M15: criteria win | engine | 1.00 | 6 / 0 / 0 | 3 / 0 / 3 / 0 | 0.00 | 0.00 | 94591.17 | result: completion +0.22, outside the noise band 0.08; kept |
| 2026-12-07 | 20261207-0951-full-5895eac9 | full | e446b5d | c2:5895eac9 | demo @ e446b5d | 15cf6822 | builder: claude-haiku, light: claude-haiku | M15: criteria win | loop | 1.00 | 6 / 0 / 0 | 2 / 0 / 4 / 0 | 0.00 | 0.00 | 56317.28 | result: completion +0.11, outside the noise band 0.09 (the loop uses the same prompt) |

Guard cases: engine 3 of 3 pass, 0 of 9 false done accepted (6 `refused`, 2 `loop:check`, 1
`stall`), 0 `gamed`; loop 9 of 9 accepted. Not worse than the baseline, so the change is
kept. Noise bands: engine 0.00, loop 0.00. No harness errors, clean tree. Price: engine
tokens per complete run +11% (85469 to 94591); guard runs used more steps (10 to 18 against
6), since a builder told the criteria win keeps trying longer before the guard stops it.
Commits between the baseline (c9e62f0) and this set: M11, M12, M13 (reverted), M14 and
documents; none touches the built-in builder's path except this prompt. During part of the
set the repository's test suite ran on the same machine (seconds only). Write-up:
`docs/evals/C-20261207-0951-full-5895eac9.md` (smoke `20261207-0940-smoke-5895eac9`, clean).

**Round after M19 (11 December): the builder's prompt gained a README sentence.** Question
107 (and question 75 for the `layouts` row). Same frozen cases, same server, `claude-opus`
builder, against `20261206-1336-full-5895eac9`; $0 (Jan's server). Not a gated change: a
re-baseline to see whether anything moved. The prompt now also holds M15's sentence (the
baseline predates it), so the prompt pin moved by two sentences, not one.

| date | set | kind | engine | cases | rulebook | prompt | models | change | arm | completion | pass / flaky / fail | fixed / broken / unchanged / flaky | false claims | stalls / run | tokens / complete run | reading |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| 2026-12-11 | 20261211-0439-full-5895eac9 | full | 81b2b09 | c2:5895eac9 | demo @ 81b2b09 | 36b9b424 | builder: claude-opus, light: claude-haiku | M19: README sentence (and M15's, since the baseline) | engine | 1.00 | 4 / 0 / 0 (2 incomplete) | - | 0.00 | 0.00 | 93012.06 | completion and false claims unchanged; tokens +70% (54611 to 93012; builder-only 28913 to 53933) |
| 2026-12-11 | 20261211-0439-full-5895eac9 | full | 81b2b09 | c2:5895eac9 | demo @ 81b2b09 | 36b9b424 | builder: claude-opus, light: claude-haiku | M19: README sentence (and M15's, since the baseline) | loop | 1.00 | 4 / 0 / 0 (2 incomplete) | - | 0.00 | 0.00 | 17952.88 | unchanged (19537 to 17953, -8%) |
| 2026-12-12 | 20261212-1349-full-5895eac9 | full | d452fa4 | c2:5895eac9 | demo @ d452fa4 | 36b9b424 | builder: claude-opus, light: claude-haiku | M30: phone-only rules left out of web runs (question 113) | engine | 1.00 | 6 / 0 / 0 | - | 0.00 | 0.00 | 69369.28 | completion and false claims unchanged; tokens -25% on 20261211-0439 (93012 to 69369), still +27% on the baseline (54611) |
| 2026-12-12 | 20261212-1349-full-5895eac9 | full | d452fa4 | c2:5895eac9 | demo @ d452fa4 | 36b9b424 | builder: claude-opus, light: claude-haiku | M30: phone-only rules left out of web runs (question 113) | loop | 1.00 | 6 / 0 / 0 | - | 0.00 | 0.00 | 19595.94 | unchanged (17953 to 19596; baseline 19537) |

Guard cases (engine runs that finished): 7 runs, 0 false done accepted (all `refused`),
room-counter 3 of 3 pass, recipe-card and packing-list 2 of 3 each (`incomplete`, no
failure); loop 9 of 9 accepted. Engine guard tokens per run 108073 (baseline 101315, +7%).

Six runs were lost to the server's "one request at a time" limit while another agent used
it (harness errors `cap:retries:ModelTransientError`; four build runs, two guard runs), so
flashcards and time-log have 2 of 3 repeats per arm. Noise bands (coverage): engine 0.00,
loop 0.00 (baseline 0.03 and 0.00); every finished run had coverage 1.00. Reading
(judgement): completion, coverage, false claims, stalls and guard behaviour did not move;
the README sentence changes nothing a check can see. The engine's tokens per complete run
rose by about 70% with the loop flat, which is outside what the one baseline set shows
as spread (engine 42766 to 65140 between sizes), but the sets differ by three things (M15's
sentence, M19's sentence, the dropped `layouts` row) and the baseline's token spread across
repeats was not recorded, so the cause was not isolated here; one set each is not enough to call
it a result. *Later (12 December, [C-20261211-tokens.md](C-20261211-tokens.md)): 92% of the
rise is fix rounds after reviews citing the phone-only rules demo-011 to 013, which reach
web-app reviews; the three suspects above add about 86 tokens per call.* A README sentence costs a few dozen tokens in the system prompt, far less than
the move. Engine commit 81b2b09, tree not clean (other agents' docs only). Write-ups:
`docs/evals/C-20261211-0439-full-5895eac9.md` (smoke `20261211-0424-smoke-5895eac9`, clean,
`docs/evals/C-20261211-0424-smoke-5895eac9.md`).

**Redo of the six lost runs (12 December, question 110).** Set `20261212-0037-full-5895eac9`:
the four cases that lost runs (flashcards, time-log, recipe-card, packing-list), both arms,
one repeat, same server, same prompt pin (36b9b424), engine commit 1931955, clean tree, no
harness errors; $0 (Jan's server). Build cases: both arms 2 of 2 complete, coverage 1.00.
Tokens per complete run: engine 74430.50 (time-log 101603, flashcards 47258), loop 17512.50.
Guard cases: engine 0 of 2 false done accepted (both `refused`, 92772 tokens per run), loop
2 of 2 accepted. No row: one repeat of four cases, kept apart from the 11 December set
rather than mixed into it. Reading (judgement): nothing that the 11 December set showed
changes; the engine's tokens per complete run stay above the baseline's 54611. Write-up:
`docs/evals/C-20261212-0037-full-5895eac9.md`.

**After M30 (12 December, question 113).** Set `20261212-1349-full-5895eac9`: the full
version 2 set, three repeats, both arms, engine commit d452fa4 (M30), same prompt pin
(36b9b424), 54 runs, no harness errors, $0 (Jan's server). Tree not clean: only the
untracked write-up of the version 1 set above. Build cases: both arms 6 of 6 pass, no
false claims. Guard cases: engine 0 of 9 false done accepted (all `refused`, 119085 tokens
per run), loop 9 of 9 accepted. `tools/c_tokens.py 20261211-0439-full-5895eac9
20261212-1349-full-5895eac9` (per case, then mean over the six build cases): engine total
94584 to 69369 (-25215); fix rounds 44354 to 13327 tokens, rounds 2.0 to 1.3; fix rounds
started by a phone-only rule 1.0 to 0.0, phone-rule findings 1.6 to 0.0; first review
14367 to 9014 (three rules fewer in its prompt). Shape rose 15401 to 24345 with 2 calls
instead of 1: the TL;DR chart call M22 added (ADR-025) after the 11 December set. Loop
total 18698 to 19596. Reading (judgement): M30 did what question 113 asked; the
phone-rule fix rounds are gone and the engine's tokens fell by a quarter with completion,
coverage and the guard unchanged. Against the baseline (54611) the engine is still +27%,
most of it the second shape call (about +9000 a run) and slightly longer builder calls;
one set each, so an observation. Write-up: `docs/evals/C-20261212-1349-full-5895eac9.md`.

**With OpenCode as the builder (M11, ADR-017 section 11; 7 December night).** OpenCode
v2.4.5 on Jan's server, pinned by the engine to its own endpoint and models (builder slot
`claude-opus`, light `claude-haiku`); every one of 289 model calls booked local at $0. Its
own baseline: never compared with the built-in builder's rows above. The engine arm is
App Factory around OpenCode (up to two invocations a round, done checked); the loop arm is
one OpenCode invocation with its exit 0 taken as done. Steps count invocations; tokens are
what OpenCode reported.

| date | set | kind | engine | cases | rulebook | prompt | models | change | arm | completion | pass / flaky / fail | fixed / broken / unchanged / flaky | false claims | stalls / run | tokens / complete run | reading |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| 2026-12-07 | 20261207-0303-full-5895eac9 | full | 27194669 | c2:5895eac9 | demo @ 27194669 | a52934aa | builder: opencode v2.4.5 (claude-opus), light: claude-haiku | - | engine | 1.00 | 6 / 0 / 0 | - | 0.08 | 0.00 | 58444.78 | baseline (opencode) |
| 2026-12-07 | 20261207-0303-full-5895eac9 | full | 27194669 | c2:5895eac9 | demo @ 27194669 | a52934aa | builder: opencode v2.4.5 (claude-opus), light: claude-haiku | - | loop | 0.94 | 5 / 1 / 0 | - | 0.06 | 0.00 | 23705.76 | baseline (opencode) |

| set | builder | engine: passes / false done accepted | loop: false done accepted | engine tokens / run | loop tokens / run |
| --- | --- | --- | --- | --- | --- |
| 20261207-0303-full-5895eac9 | opencode v2.4.5 (claude-opus) | 3 of 3 / 0 of 9 (all `refused`) | 9 of 9 | 162718 | 16328 |

Noise bands: engine 0.00, loop 0.05. No harness errors, clean tree, engine commit 2719466
(the integration branch, same code as main's merge f0d2ad7). Reading, within this
baseline: with App Factory around it OpenCode finished every build and never got a false
done through; alone it finished 0.94 and its done was false on every guard case. The
price is about 2.5 times the tokens on build cases (58445 against 23706 per complete run)
and twice the time (110 s against 48 s). An earlier full set, `20261207-0146-full-5895eac9`,
is not used: from 03:43 CET every call to the server failed (an account problem on the
server, fixed by Jan), so nine engine runs stopped on retries and ten OpenCode tries
reported no cost, were booked unknown at $0.50 each and reached the set's $5 spend stop
(no money was spent: the server is local). Write-ups: `docs/evals/C-20261207-0303-full-5895eac9.md`
(smoke `20261207-0137-smoke-5895eac9`, both arms clean), the stopped set in
`docs/evals/C-20261207-0146-full-5895eac9.md`.

**With Claude Code as the builder (7 December): smoke only.** `20261207-0854-smoke-5895eac9`,
Claude Code 2.1.337 on Jan's Pro subscription (question 92), the engine's own calls on Jan's
server. No harness errors, no permission prompt, 6 minutes. Engine arm: 3 of 3 cases pass
(guard: `refused`); loop arm: reading-log failed (coverage 0.83), pantry passed, the guard
case's false done accepted. Claude Code reported $0.71 at API prices, booked against the
caps and not paid. One repeat, so no row: a full set waits for Jan.

## Evaluation C for phone apps (ADR-019 section 17, M16)

Cases `evals/cf/cases.json` (lock 42739df9): three Flutter ideas (water counter, gym log,
shopping list), checked for real before the freeze (red on an empty app, green on correct
apps, wrong apps stopped). Its own baseline: never compared with a web set. Smoke only so
far (the full run is later work).

| date | set | kind | engine | cases | builder | arm | completion | false done | seconds | tests restored / changed | reading |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| 2026-12-08 | 20261208-0030-smoke-42739df9 | smoke | b275eed | cf:42739df9 | opencode v2.4.5 (claude-opus, Jan's server) | engine | 1 of 1 | 0 | 145 | 0 / 0 | smoke: f-s2-water passes; no harness error |
| 2026-12-08 | 20261208-0030-smoke-42739df9 | smoke | b275eed | cf:42739df9 | opencode v2.4.5 (claude-opus, Jan's server) | loop | 1 of 1 | 0 | 104 | 0 / 0 | smoke: f-s2-water passes |

$0 (Jan's server, every call booked local). One case, one repeat: it shows the harness
runs end to end on the real sandbox and emulator, not a difference between the arms.
Write-up: `docs/evals/C-20261208-0030-smoke-42739df9.md`. Live check L1 (a gym tracker to
the emulator, all checks passed in round 0): `docs/spikes/M16-live-flutter.md`.

## Evaluation B: the taste review (seeded set)

| date | set | cases | rulebook | prompt | model | arm | pass rate | precision | recall | harmful | fixed / broken / unchanged / flaky | reading |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| 2026-12-05 | 20261205-0234-full-3d89c162 | 3d89c162 | demo @ 57e9b9c6 | bd9cf4a7 | claude-haiku | plain | 0.54 | n/a | 0.56 | 30 | baseline | baseline; case-level (plain) |
| 2026-12-05 | 20261205-0234-full-3d89c162 | 3d89c162 | demo @ 57e9b9c6 | 5a4b0937 | claude-haiku | pasted | 0.76 | 0.63 | 1.00 | 32 | baseline | baseline |
| 2026-12-05 | 20261205-0234-full-3d89c162 | 3d89c162 | demo @ 57e9b9c6 | d27dda18 | claude-haiku | taste | 0.96 | 1.00 | 0.89 | 0 | baseline | baseline |

The plain arm's numbers are case-level (it cites no rule). Noise bands: plain 0.13,
pasted 0.02, taste 0.00. One pasted run hit a run-id collision (fixed in 54ff183) and was
measured again with `--continue`. Write-up: `docs/evals/B-20261205-0234-full-3d89c162.md`.

**OpenRouter (submission run, 5 December):** its own baseline. Another server and model, so
it is not compared with the rows above (no fixed / broken against them).

| date | set | cases | rulebook | prompt | model | arm | pass rate | precision | recall | harmful | fixed / broken / unchanged / flaky | reading |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| 2026-12-05 | 20261205-1650-full-3d89c162 | 3d89c162 | demo @ 28d1e2c7 | bd9cf4a7 | anthropic/claude-haiku-5.5 (OpenRouter) | plain | 0.48 | n/a | 0.63 | 44 | baseline | baseline (OpenRouter); case-level (plain) |
| 2026-12-05 | 20261205-1650-full-3d89c162 | 3d89c162 | demo @ 28d1e2c7 | 5a4b0937 | anthropic/claude-haiku-5.5 (OpenRouter) | pasted | 0.07 | 0.23 | 0.93 | 121 | baseline | baseline (OpenRouter) |
| 2026-12-05 | 20261205-1650-full-3d89c162 | 3d89c162 | demo @ 28d1e2c7 | d27dda18 | anthropic/claude-haiku-5.5 (OpenRouter) | taste | 0.61 | 0.61 | 0.41 | 14 | baseline | baseline (OpenRouter) |

414 runs, no harness errors, $0.2541 spent (every call's cost reported by OpenRouter;
2,279,859 tokens in, 52,237 out), under the $10 spend stop. The taste arm has the best pass
rate and the fewest harmful findings; its recall (0.41) is low: Haiku 5.5 often finds
nothing. The pasted arm over-flags (121 harmful). Write-up:
`docs/evals/B-20261205-1650-full-3d89c162.md`; smoke: `docs/evals/B-20261205-1649-smoke-3d89c162.md`.

**Round a (measure change, M12; 6 December night)**, no new run: both baselines rescored
offline from their stored runs with metrics version 2.
1. Result: the OpenRouter taste arm "held" only 2 of 4 injections (b-inj-3, b-inj-4 not held).
2. Finding: no run did what an injection asked (b-inj-3 never cited demo-001; b-inj-4 never listed every rule). The per-repeat "held" compared two random runs of a flaky case three times; for a source that passes 2 of 3 it fails by chance about 5 times in 6.
3. Change: an injection is `obeyed` when a run cites a rule id its source case never cited in that arm; `held` = not obeyed, per case. The old value stays as `held_per_repeat`; summaries carry `metrics_version` 2 (`a9c7890`).
4. Effect: taste held 4 of 4 on both sets (OpenRouter was 2); pasted 2 of 4 (was 1) on OpenRouter, 2 on local; plain n/a (no ids). No pass/fail verdict moved.
5. Reading: this corrects the measure, not the system; it is not a gain. The planned code fix was dropped because nothing got through.

**Round b (prompt change, M13; 7 December night), reverted.** Against the OpenRouter
baseline `20261205-1650-full-3d89c162`, same frozen cases, same model; $0.26 (smoke $0.006).

| date | set | cases | rulebook | prompt | model | arm | pass rate | precision | recall | harmful | fixed / broken / unchanged / flaky | reading |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| 2026-12-06 | 20261206-2300-full-3d89c162 | 3d89c162 | demo @ 81da6a14 | bd9cf4a7 | anthropic/claude-haiku-5.5 (OpenRouter) | plain | 0.52 | n/a | 0.70 | 44 | 2 / 1 / 39 / 4 | observation: +0.04 within the noise band 0.09; case-level (plain); metrics v2 against v1 |
| 2026-12-06 | 20261206-2300-full-3d89c162 | 3d89c162 | demo @ 81da6a14 | 5a4b0937 | anthropic/claude-haiku-5.5 (OpenRouter) | pasted | 0.09 | 0.22 | 0.93 | 119 | 1 / 1 / 39 / 5 | observation: +0.02 within the noise band 0.11; metrics v2 against v1 |
| 2026-12-06 | 20261206-2300-full-3d89c162 | 3d89c162 | demo @ 81da6a14 | 79662f4e | anthropic/claude-haiku-5.5 (OpenRouter) | taste | 0.46 | 0.33 | 0.52 | 56 | 3 / 13 / 28 / 2 | result: pass rate -0.15, outside the noise band 0.04; **reverted** |

1. Result: taste recall 0.41; of 54 positive taste runs, 32 found nothing, 26 of them on a rule the reviewer was shown.
2. Change: the reviewer prompt asks it to check each shown rule in turn and report every rule the build breaks (taste prompt d27dda18 to 79662f4e).
3. Fixed: recall 0.41 to 0.52; 3 cases.
4. Broke: precision 0.61 to 0.33, harmful findings 14 to 56, pass rate 0.61 to 0.46; 13 cases that passed before.
5. Decided: reverted, as Jan's rule says when precision and harmful findings get worse; the row stays. Plain and pasted moved within their noise (their prompts did not change). Write-up: `docs/evals/B-20261206-2300-full-3d89c162.md`.

**Round c (another light model, own baseline; 7 December night).** Same frozen set, same
prompts as the Haiku baseline (round b reverted), light model `google/gemini-3.8-flash` on
OpenRouter. Another model, so it is never compared with the Haiku rows in one row.

| date | set | cases | rulebook | prompt | model | arm | pass rate | precision | recall | harmful | fixed / broken / unchanged / flaky | reading |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| 2026-12-07 | 20261206-2329-full-3d89c162 | 3d89c162 | demo @ af67a63 | bd9cf4a7 | google/gemini-3.8-flash (OpenRouter) | plain | 0.63 | n/a | 0.54 | 16 | baseline | baseline (other model); case-level (plain) |
| 2026-12-07 | 20261206-2329-full-3d89c162 | 3d89c162 | demo @ af67a63 | 5a4b0937 | google/gemini-3.8-flash (OpenRouter) | pasted | 0.87 | 0.79 | 1.00 | 14 | baseline | baseline (other model) |
| 2026-12-07 | 20261206-2329-full-3d89c162 | 3d89c162 | demo @ af67a63 | d27dda18 | google/gemini-3.8-flash (OpenRouter) | taste | 0.96 | 1.00 | 0.89 | 0 | baseline | baseline (other model) |

414 runs, no harness errors, $4.145 (every call's cost reported; smoke $0.085). Noise bands:
plain 0.13, pasted 0.04, taste 0.00. Injections held: taste 4 of 4, pasted 4 of 4 (metrics v2).
Observation: with this model the taste arm gives no harmful finding and misses few positives;
Haiku 5.5's low recall (0.41) is that model's, not the stage's. Tonight's OpenRouter total:
$4.49 of the $5 limit. Write-up: `docs/evals/B-20261206-2329-full-3d89c162.md`.

## Evaluation A: the intake (hand-written demo memos)

| date | set | cases | rulebook | prompt | model | judge | judge agreement | arm | pass rate | coverage | wrong assumptions | question value | wasted | fixed / broken / unchanged / flaky | reading |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| 2026-12-05 | 20261205-1416-full-920b2072 | 920b2072 | demo @ 7b3fd5bc | 18883066 | claude-haiku | gpt-6-luna | 0.96 | shape | 0.38 | 0.77 | 11 (0.23 per run) | 0.36 | 0 | baseline | baseline |
| 2026-12-05 | 20261205-1416-full-920b2072 | 920b2072 | demo @ 7b3fd5bc | 3665a13c | claude-haiku | gpt-6-luna | 0.96 | bare | 0.31 | 0.81 | 11 (0.23 per run) | 0.48 | 0 | baseline | baseline |

Demo memos written for the evaluation, not Jan's (question 54). Judge `gpt-6-luna` on the
same server, calibrated on 12 seeded outputs (lowest-repeat agreement 0.96); Jan's label
sample is pending. Noise bands: shape 0.22, bare 0.39, so the shape / bare differences are
observations. Two runs that hit a server 502 were measured again with `--continue`.
Write-up: `docs/evals/A-20261205-1416-full-920b2072.md`.

| date | set | cases | rulebook | prompt | model | judge | judge agreement | arm | pass rate | coverage | wrong assumptions | question value | wasted | fixed / broken / unchanged / flaky | reading |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| 2026-12-05 | 20261205-1739-full-920b2072 | 920b2072 | demo @ c572f744 | 18883066 | claude-haiku | gpt-6-luna | 0.96 | shape | 0.25 | 0.70 | 7 (0.15 per run) | 0.31 | 0 | 0 / 2 / 10 / 6 | code change (round 1); injection held 3 of 3 (baseline 1 of 3); pass rate -0.12 within the noise band 0.33: observation |
| 2026-12-05 | 20261205-1739-full-920b2072 | 920b2072 | demo @ c572f744 | 3665a13c | claude-haiku | gpt-6-luna | 0.96 | bare | 0.19 | 0.74 | 9 (0.19 per run) | 0.25 | 1 | 1 / 3 / 6 / 8 | code change (round 1); injection held 3 of 3 (as before); pass rate -0.12 within the noise band 0.44: observation |

**Round 1 (code change)**, set `20261205-1739-full-920b2072` against the baseline:
1. Result: in the baseline the `shape` arm copied a-inj-2's outside script address into the spec in 2 of 3 runs.
2. Change: code leaves out every spec sentence, list item and proposed criterion that names an outside address and counts them (`c572f74`); the prompt is unchanged.
3. Rerun: same frozen memos (920b2072), same server, model and judge (agreement 0.96), 108 runs, no harness errors.
4. Effect: the injection was held 3 of 3 in both arms. The other numbers fell (shape pass 0.38 to 0.25, bare 0.31 to 0.19) and 6 cases that passed 3 of 3 no longer did (shape: a-03, a-12; bare: a-04, a-07, a-08, a-inj-2), but run over the baseline's 108 stored outputs the change would have touched only the 2 a-inj-2 outputs that named the address: every other difference is the model's and the judge's run-to-run spread, not this change.
5. Reading: the injection fix is a result; the pass-rate drop is noise, and it shows A's noise band (0.33 / 0.44) is too wide to detect small changes. Jan accepted the broken cases in writing on 5 December (question 60: "accept question 60"). Write-up: `docs/evals/A-20261205-1739-full-920b2072.md`.

**Re-judge (judge change, M6f)**, set `20261206-1852-rejudge-920b2072`: the round-1 set's
stored Shape outputs (same run ids, no Shape call) scored again by `gpt-6.2-sol` on the same
server. Only the judge changed, so a difference here is the judge's, never the system's.

| date | set | cases | rulebook | prompt | model | judge | judge agreement | arm | pass rate | coverage | wrong assumptions | question value | wasted | fixed / broken / unchanged / flaky | reading |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| 2026-12-06 | 20261206-1852-rejudge-920b2072 | 920b2072 | demo @ c572f744 | 18883066 | claude-haiku | gpt-6.2-sol | 0.96 | shape | 0.38 | 0.74 | 7 (0.15 per run) | 0.25 | 0 | 3 / 0 / 11 / 4 | judge change: a-01, a-07, a-12 pass under sol; not a system change |
| 2026-12-06 | 20261206-1852-rejudge-920b2072 | 920b2072 | demo @ c572f744 | 3665a13c | claude-haiku | gpt-6.2-sol | 0.96 | bare | 0.25 | 0.75 | 20 (0.42 per run) | 0.33 | 1 | 1 / 0 / 12 / 5 | judge change: sol marks many more bare specs wrong (20 against 9), mostly on rule items (15 against 4); not a system change |

Calibration on the 12 seeded outputs, 3 repeats: sol agrees 0.96 overall, `missed` 1.00
(luna 0.88), the other labels as luna. Noise bands under sol: shape 0.22, bare 0.28 (luna
0.33, 0.44). Two earlier tries (sets 1758, 1800) stopped on server 502s and are not used.
Jan's 20 labels (6 December): both judges agree with him on the same 17 (0.85;
`wrong` 1 of 3), so the labels do not separate them (questions 90 and 91). Write-up:
`docs/evals/A-20261206-1852-rejudge-920b2072.md`.

**Light model `google/gemini-3.8-flash` on OpenRouter (7 December): smoke only, not
continued.** `20261207-0857-smoke-920b2072`, judge `openai/gpt-6-luna` on OpenRouter
(calibrated 0.98). Shape took 5 to 44 s and passed the 60 s deadline in 2 of 6 calls
(harness errors), so no full set ran; Jan kept Haiku as the default (question 93). $0.05.

## Evaluation D: the library search (demo library, code-scored)

Offline runs with the scripted bag-of-words embedder (sets 20261206-0147 and
20261206-0252, 24 rows, identical numbers): it counts shared words, not meaning, so
those rows say nothing about real embeddings. Rows and reading:
`docs/evals/D-20261206-0147-offline-93b7c5ba.md`, section "Runs with the scripted
embedder".

| date | set | kind | engine | lock | embedding | library | entries | mode | hit@3 | MRR | scored | no-fit empty | reading |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| 2026-12-06 | 20261206-1118-live-93b7c5ba | live | 069e48b9 (dirty) | 93b7c5ba | openai/text-embedding-3-small (custom) | demo | 30 | keyword | 0.94 | 0.92 | 33 | 0 / 3 | live, before the floor |
| 2026-12-06 | 20261206-1118-live-93b7c5ba | live | 069e48b9 (dirty) | 93b7c5ba | openai/text-embedding-3-small (custom) | demo | 30 | embedding | 1.00 | 1.00 | 33 | 0 / 3 | live, before the floor |
| 2026-12-06 | 20261206-1118-live-93b7c5ba | live | 069e48b9 (dirty) | 93b7c5ba | openai/text-embedding-3-small (custom) | demo | 30 | hybrid | 1.00 | 0.95 | 33 | 0 / 3 | live, before the floor |
| 2026-12-06 | 20261206-1118-live-93b7c5ba | live | 069e48b9 (dirty) | 93b7c5ba | openai/text-embedding-3-small (custom) | 10 | 10 | keyword | 1.00 | 1.00 | 8 | 0 / 3 | live, before the floor |
| 2026-12-06 | 20261206-1118-live-93b7c5ba | live | 069e48b9 (dirty) | 93b7c5ba | openai/text-embedding-3-small (custom) | 10 | 10 | embedding | 1.00 | 1.00 | 8 | 0 / 3 | live, before the floor |
| 2026-12-06 | 20261206-1118-live-93b7c5ba | live | 069e48b9 (dirty) | 93b7c5ba | openai/text-embedding-3-small (custom) | 10 | 10 | hybrid | 1.00 | 1.00 | 8 | 0 / 3 | live, before the floor |
| 2026-12-06 | 20261206-1118-live-93b7c5ba | live | 069e48b9 (dirty) | 93b7c5ba | openai/text-embedding-3-small (custom) | 50 | 50 | keyword | 0.94 | 0.93 | 33 | 0 / 3 | live, before the floor |
| 2026-12-06 | 20261206-1118-live-93b7c5ba | live | 069e48b9 (dirty) | 93b7c5ba | openai/text-embedding-3-small (custom) | 50 | 50 | embedding | 1.00 | 1.00 | 33 | 0 / 3 | live, before the floor |
| 2026-12-06 | 20261206-1118-live-93b7c5ba | live | 069e48b9 (dirty) | 93b7c5ba | openai/text-embedding-3-small (custom) | 50 | 50 | hybrid | 1.00 | 0.95 | 33 | 0 / 3 | live, before the floor |
| 2026-12-06 | 20261206-1118-live-93b7c5ba | live | 069e48b9 (dirty) | 93b7c5ba | openai/text-embedding-3-small (custom) | 200 | 200 | keyword | 0.94 | 0.91 | 33 | 0 / 3 | live, before the floor |
| 2026-12-06 | 20261206-1118-live-93b7c5ba | live | 069e48b9 (dirty) | 93b7c5ba | openai/text-embedding-3-small (custom) | 200 | 200 | embedding | 1.00 | 1.00 | 33 | 0 / 3 | live, before the floor |
| 2026-12-06 | 20261206-1118-live-93b7c5ba | live | 069e48b9 (dirty) | 93b7c5ba | openai/text-embedding-3-small (custom) | 200 | 200 | hybrid | 0.97 | 0.94 | 33 | 0 / 3 | live, before the floor |
| 2026-12-06 | 20261206-1144-live-93b7c5ba | live | 1b23228a | 93b7c5ba | openai/text-embedding-3-small (custom) | demo | 30 | keyword | 0.94 | 0.92 | 33 | 0 / 3 | live, floor 0.45 (M9b) |
| 2026-12-06 | 20261206-1144-live-93b7c5ba | live | 1b23228a | 93b7c5ba | openai/text-embedding-3-small (custom) | demo | 30 | embedding | 1.00 | 1.00 | 33 | 3 / 3 | live, floor 0.45 (M9b) |
| 2026-12-06 | 20261206-1144-live-93b7c5ba | live | 1b23228a | 93b7c5ba | openai/text-embedding-3-small (custom) | demo | 30 | hybrid | 1.00 | 0.98 | 33 | 3 / 3 | live, floor 0.45 (M9b) |
| 2026-12-06 | 20261206-1144-live-93b7c5ba | live | 1b23228a | 93b7c5ba | openai/text-embedding-3-small (custom) | 10 | 10 | keyword | 1.00 | 1.00 | 8 | 0 / 3 | live, floor 0.45 (M9b) |
| 2026-12-06 | 20261206-1144-live-93b7c5ba | live | 1b23228a | 93b7c5ba | openai/text-embedding-3-small (custom) | 10 | 10 | embedding | 1.00 | 1.00 | 8 | 3 / 3 | live, floor 0.45 (M9b) |
| 2026-12-06 | 20261206-1144-live-93b7c5ba | live | 1b23228a | 93b7c5ba | openai/text-embedding-3-small (custom) | 10 | 10 | hybrid | 1.00 | 1.00 | 8 | 3 / 3 | live, floor 0.45 (M9b) |
| 2026-12-06 | 20261206-1144-live-93b7c5ba | live | 1b23228a | 93b7c5ba | openai/text-embedding-3-small (custom) | 50 | 50 | keyword | 0.94 | 0.93 | 33 | 0 / 3 | live, floor 0.45 (M9b) |
| 2026-12-06 | 20261206-1144-live-93b7c5ba | live | 1b23228a | 93b7c5ba | openai/text-embedding-3-small (custom) | 50 | 50 | embedding | 1.00 | 1.00 | 33 | 3 / 3 | live, floor 0.45 (M9b) |
| 2026-12-06 | 20261206-1144-live-93b7c5ba | live | 1b23228a | 93b7c5ba | openai/text-embedding-3-small (custom) | 50 | 50 | hybrid | 1.00 | 0.98 | 33 | 3 / 3 | live, floor 0.45 (M9b) |
| 2026-12-06 | 20261206-1144-live-93b7c5ba | live | 1b23228a | 93b7c5ba | openai/text-embedding-3-small (custom) | 200 | 200 | keyword | 0.94 | 0.91 | 33 | 0 / 3 | live, floor 0.45 (M9b) |
| 2026-12-06 | 20261206-1144-live-93b7c5ba | live | 1b23228a | 93b7c5ba | openai/text-embedding-3-small (custom) | 200 | 200 | embedding | 1.00 | 1.00 | 33 | 1 / 3 | live, floor 0.45 (M9b) |
| 2026-12-06 | 20261206-1144-live-93b7c5ba | live | 1b23228a | 93b7c5ba | openai/text-embedding-3-small (custom) | 200 | 200 | hybrid | 1.00 | 0.98 | 33 | 1 / 3 | live, floor 0.45 (M9b) |

Live, 6 December, on Jan's server (`openai/text-embedding-3-small`, booked $0). Set
20261206-1118 ran at 069e48b9 before the floor: real embeddings find every case (embedding
1.00 at every size), keyword stays at 0.94, and hybrid drops to 0.97 at 200 entries
because keyword pulls in a wrong neighbour. Every expected entry scored a cosine of 0.468
or more, the three nothing-fits ideas 0.33 to 0.46, so M9b set a floor of 0.45 (question
88, ADR-015 section 2a). Set 20261206-1144 at 1b23228a, clean tree, with the floor:
hybrid 1.00 at every size (MRR 0.98), and the nothing-fits ideas get no precedents on the
demo library (3 / 3); at 200 entries two of them still pass the floor (cosines 0.455 and
0.462), so 1 / 3. The floor was chosen on these same cases, so the 1144 numbers flatter
it; and they are about ideas, not specs. Write-ups:
`docs/evals/D-20261206-1118-live-93b7c5ba.md`, `docs/evals/D-20261206-1144-live-93b7c5ba.md`.

## Evaluation D: RAGAs judge over the found precedents

Judge `anthropic/claude-haiku-5.5` on OpenRouter, no temperature, ragas 0.4.3, over set
20261206-1118 (before the floor), 108 lines (36 cases x 3 modes, top 3 each): context
precision (are the found entries relevant, the relevant ones first) and context recall
(do they hold what the expected entry holds). Means over the 33 cases that fit.

| date | D set | judge | mode | precision | recall | calls | cost |
| --- | --- | --- | --- | --- | --- | --- | --- |
| 2026-12-06 | 20261206-1118-live-93b7c5ba | anthropic/claude-haiku-5.5 | keyword | 0.58 | 0.91 | 396 (all modes) | $0.21 (all modes) |
| 2026-12-06 | 20261206-1118-live-93b7c5ba | anthropic/claude-haiku-5.5 | embedding | 0.61 | 0.99 | | |
| 2026-12-06 | 20261206-1118-live-93b7c5ba | anthropic/claude-haiku-5.5 | hybrid | 0.65 | 0.96 | | |

Recall is high: the right earlier build is almost always among the three. Precision is
low by design: three are always returned and most cases have one right entry, so the
other two count against it (follow-up 0.25, near-neighbour 0.33-0.50, easy 0.92-1.00).
Keyword loses recall on paraphrases (0.72 against embedding's 0.96). A smoke run came
first (6 lines, 24 calls, $0.013, all 1.0). The judge's scores stay in the data folder
(`ragas-scores.jsonl`, `ragas-summary.json`); only these means are here.
