# App Factory evaluation

Each full run used cases fixed in advance. A case passes when it passes every repeat.
Cases that flip are marked flaky. Small changes within the usual spread between repeats
are observations. The same set ID appears in the write-up title and in the regression
table. Scripted software tests check that the engine works without a live model.

## A. Does intake fill in the right details around the idea?

- **Cases and scoring.** The team wrote demo voice memos and the details a person might
  add later. A calibrated judge scored what Shape got right, asked about, missed or
  assumed wrongly. A pass covered every scored detail with no wrong guesses. Details
  that would only emerge after a prototype were left out.
  [Case design](../decisions/ADR-012-evaluation-a.md)
- **Baseline.** With rules, coverage was 0.77. Without rules it was 0.81. Both made 11
  wrong assumptions. These results leave the effect of rules on intake uncertain.
  [Write-up](A-20261205-1416-full-920b2072.md) · [A baseline rows](regression.md)
- **Rounds.** Code began dropping outside addresses from the spec and caught the planted
  address on rerun. Ordinary pass rates fell within the noise band. Scoring the same saved
  replies with another judge changed some verdicts. Both judges agreed with the single
  human labeler at 0.85 overall, with weaker agreement on wrong assumptions.
  [Address filter](A-20261205-1739-full-920b2072.md) · [Re-scoring](A-20261206-1852-rejudge-920b2072.md) · [A round and re-judge rows](regression.md)
- **Limits.** Real memos and dated additions were unavailable for this set. Question value
  means the question covered an open item. Measuring whether an answer changed the spec
  would need a person to answer it. [Baseline caveats](A-20261205-1416-full-920b2072.md)

## B. Does taste review catch what should be corrected, and does Learn draft good rules?

- **Cases and scoring.** Small demo apps were paired with versions that broke a rule.
  Clean cases should draw no findings. Broken cases should draw the expected rule ID,
  or a finding in plain review, which uses no IDs. The set included near misses and
  planted instructions. Code counted missed problems, false findings and wrong citations.
  [Case design](../decisions/ADR-011-evaluation-b.md)
- **Baselines.** With local Haiku, case pass rates for plain review, pasted rules and
  the taste stage were 0.54, 0.76 and 0.96. In the separate OpenRouter baseline, the
  taste stage had the best pass rate, 0.61, but recall was 0.41.
  [Local write-up](B-20261205-0234-full-3d89c162.md) · [OpenRouter write-up](B-20261205-1650-full-3d89c162.md) · [B baseline rows](regression.md)
- **Rounds.** Re-scoring the stored runs showed that the old way of scoring planted
  instructions could mistake normal variation for a failure. The check changed and the
  pass verdicts stayed the same. A prompt asking the reviewer to check every shown rule
  raised recall to 0.52 but produced 56 harmful findings, up from 14. The prompt was
  reverted. The separate Gemini baseline is covered under model choice below.
  [Scoring change](../decisions/ADR-011-evaluation-b.md) · [Reverted rerun](B-20261206-2300-full-3d89c162.md) · [B rounds](regression.md)
- **Limits.** The apps were made for the test. The real set needs before-and-after
  corrections split by date and project. Learn still needs human accept, edit or reject
  labels. The growing-rulebook check was cut from the final review scope.
  Open questions and final review cuts (a question for the owner, kept private)

## C. Does a build finish, stay on course and recover?

- **Cases and scoring.** The team wrote web app ideas from simple tools to apps with saved
  data. The later set added harder builds and cases with conflicting checks. The engine
  and plain loop used the same builder, model and browser checks within a set. Completion
  meant every check passed. The trace tracked progress, stalls, loops and false claims of
  being done. [Original design](../decisions/ADR-010-evaluation-c.md) · [Later design](../decisions/ADR-016-evaluation-c-v2.md)
- **Baselines.** On the original set, completion was 0.93 for the engine and 1.00 for the
  loop. On the harder set it was 0.94 and 1.00 with Opus, and 0.78 and 0.89 with Haiku.
  The engine used more tokens per completed build in each of these comparisons.
  [Original set](C-20261205-0110-full-4ac3e96e.md) · [Harder set with Opus](C-20261206-1336-full-5895eac9.md) · [Harder set with Haiku](C-20261206-1544-full-5895eac9.md) · [C baseline rows](regression.md)
- **Check change and recovery.** Letting the browser test accept a confirmation dialog
  fixed the flaky to-do result by correcting the check. The recovery runs completed
  after a tool failure, a model timeout and a killed process, with token costs compared
  against normal runs and a restart estimate. [Browser check rerun](C-20261205-1539-full-4ac3e96e.md) · [Recovery write-up](C-20261205-0224-recovery-4ac3e96e.md) · [C check change row and recovery entry](regression.md)
- **Kept prompt change.** The failure review found that Shape's spec could conflict
  with a fixed check. Giving the checks priority raised Haiku completion to 1.00 for
  both arms. On the conflicting-check cases, the engine accepted 0 of 9 false claims
  of being done and the loop accepted 9 of 9. The engine spent more tokens per completed
  run than in its Haiku baseline. [Failure review](C-v2-why-fewer-builds.md) · [Haiku rerun](C-20261207-0951-full-5895eac9.md) · [C criteria-win rows](regression.md)
- **Round after the README sentence (11 and 12 December).** With Opus, after the
  builder's prompt gained a sentence about the app's README, completion stayed 1.00 for
  both arms. The engine accepted 0 of 7 false claims of being done and the loop 9 of 9.
  The engine's tokens per completed build rose about 70%, from 54611 to 93012, while the
  loop's stayed flat. 92% of the rise is fix rounds that followed a review citing one of the phone-only
  rules demo-011 to 013, added in M16, which nothing keeps out of web-app reviews
  ([C-20261211-tokens.md](C-20261211-tokens.md)). Fixed in M30 and retested on 12 December: with those rules kept out of web runs, the engine's tokens per completed build fell to 69369 (-25%), its fix rounds citing a phone rule went from 1.0 a run to 0, and completion (1.00) and the guard (0 of 9 false claims accepted) held; the rest of the gap to 54611 is mostly the spec chart's extra shape call (M22). Six runs were lost to the server's one-request
  limit. A small redo of those four cases on 12 December completed every build in both
  arms; the engine accepted 0 of 2 false claims and the loop 2 of 2.
  [11 December rerun](C-20261211-0439-full-5895eac9.md) · [12 December redo](C-20261212-0037-full-5895eac9.md) · [after M30](C-20261212-1349-full-5895eac9.md) · [C round after M19, the redo and M30](regression.md)
- **Limits.** The build sets were small, and the harness approved both gates and made
  no corrections, so it could not measure hands-off delivery with a person in the loop.
  Too many builds ended early to tell whether progress halfway through the budget
  predicted completion. Separate taste and precedent on/off comparisons were deferred.
  There was a full OpenCode run and smoke runs with Claude Code and for Flutter. The
  wider vendor and context comparisons were cut. The spoken-idea demo and its recording
  were left for the review. The token breakdown measures where tokens went.
  [OpenCode](C-20261207-0303-full-5895eac9.md) · [Claude Code](C-20261207-0854-smoke-5895eac9.md) · [Flutter](C-20261208-0030-smoke-42739df9.md) · [Token breakdown](C-20261205-1539-tokens.md) · [C outside-builder and phone entries](regression.md) · Final review cuts (a question for the owner, kept private)

## D. Does retrieval find the right precedent?

- **Cases and scoring.** Hand-written ideas named an expected past build in the demo
  library, or had no good match. Code checked for a hit in the top 3 and rewarded earlier
  matches. Scale runs added distractors. [Case design](../decisions/ADR-015-library-and-precedents.md) · [Scoring and scale](D-20261206-1118-live-93b7c5ba.md)
- **Baseline.** On the demo library, the hit rate was 0.94 for keyword search and 1.00
  for both embedding and hybrid search. All modes returned results even for ideas with
  no good match. The earlier scripted embedder measured shared words.
  [Live baseline](D-20261206-1118-live-93b7c5ba.md) · [Scripted runs](D-20261206-0147-offline-93b7c5ba.md) · [D baseline rows](regression.md)
- **Threshold round.** After a minimum similarity was added, hybrid search still hit
  1.00 on the demo library and correctly returned nothing for 3 / 3 no-match cases. With
  200 entries it returned nothing for 1 / 3. RAGAs also judged the relevance and coverage
  of the baseline results. [Threshold rerun](D-20261206-1144-live-93b7c5ba.md) · [D threshold and RAGAs rows](regression.md)
- **Limits.** The threshold was picked using the same cases. Real repository cases need
  verified links between past builds. The queries were short ideas, while the engine
  searches with approved specs. The effect on build quality remains open.
  [Rerun method](D-20261206-1144-live-93b7c5ba.md) · Open questions (a question for the owner, kept private)

## E. Which models, at what cost?

- **Partial evidence.** On B's frozen cases, the separate Gemini baseline had a taste
  pass rate of 0.96 and 0 harmful findings. The Gemini intake smoke hit model deadlines,
  so there was no full intake run with it. Haiku stayed the default. The B rows record
  spend. [Review write-up](B-20261206-2329-full-3d89c162.md) · [Intake smoke](A-20261207-0857-smoke-920b2072.md) · [B model rows and A smoke entry](regression.md)
- **Cut.** The full Shape, Review and Learn model comparison and the equal-cost
  planner and builder trials were cut under the brief's time and spend priorities.
  There is no E case set, baseline or regression row, so these runs give no overall
  answer about model choice at equal cost. [Evaluation plan](../00-brief.md) · Final review cuts (a question for the owner, kept private)

See “Where to judge it” in the [reviewer path](../reviewer-path.md) for the brief, checks and decisions.
