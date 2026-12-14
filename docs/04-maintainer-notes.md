# App Factory — notes for the maintaining agent

5 December 2026. Written after reading the repository as of the night of 5 December (evaluations B and C baselined, hard rule 11 built). Save as `docs/04-maintainer-notes.md`.

These are working notes, not new requirements. Intent lives in `docs/00-brief.md`; changes agreed since then live in `docs/03-ledger.md`, which wins where the two differ. Where a note here conflicts with either, stop and ask Jan.

## 1. Where the project stands

Roughly two thirds of a submittable capstone, on day 2 of 12. The engine, the built-in builder, the taste stage, the phone intake and the desktop app work live. The deadline is Wednesday 16 December.

What remains is mostly **not new code**:

- showing that evaluation results were used to improve the system (no improvement round exists yet);
- Jan's own reading and labelling;
- the README, the showcase page and a clean install;
- then the ledger's features, in its order.

The course scores "how you used the results to improve your project, and that changes didn't break cases that passed before". Baselines alone do not earn that. Until at least one improvement round is logged, it outranks every feature.

## 2. How to run an improvement round

A round is the unit the review will look at. Keep each one small and complete.

1. **Start from a result.** Name the number or the failing case that points at the change.
2. **Change one thing.** A prompt, a model, a rule's wording, a check, a cap.
3. **Rerun the same frozen set.** Same case hash, same model, same server as the baseline it is compared with.
4. **Add the row to `docs/evals/regression.md`** with fixed, broken, unchanged and flaky.
5. **Write five lines:** what the numbers showed, what changed, what it fixed, what it broke, what was decided.

Rules that keep rounds honest:

- A frozen set is never edited. A harder or corrected set is a new version with its own id and its own baseline.
- A round that made things worse is kept and marked reverted. It is evidence, not an embarrassment.
- Never compare runs across model servers or models in one row. A model swap looks like a regression.
- A difference inside the noise band is written as an observation.

## 3. Rounds that are already waiting

**The `confirm()` collision (question 53).** Shape applied rule demo-003 and wrote a confirm dialog into the spec; the browser check dismisses dialogs; the criterion "Delete removes the task" failed. The rule and the build behaved as intended, so the likely fault is the check. Recommendation for Jan: let the criteria probe accept a dialog when the spec asks for one. Expected row: fixed 1, broken 0. This is the natural first round.

**The engine costs about four times the tokens of the plain loop.** Before changing anything, break the 50,000 tokens down by stage (shape, build, review, fix rounds). Then try one saving at a time, for example skipping the review call when no reviewable rule applies.

**False "done" claims (0.29 in the engine arm).** The done check catches them, which is the guard working. A builder prompt that runs the named check before claiming done is a candidate round; the false-done rate is its measure.

**A metric that cannot be computed.** "Share of tokens spent re-reading files" needs the path stored per tool call. Store it; it is a small change that unlocks a number the brief asks for.

## 4. Making the build evaluation able to show something

The baseline says the cases are too easy: the plain loop finishes all nine. An evaluation at its ceiling cannot show an improvement or a difference between arms. Version 2 of the set should contain cases where a harness plausibly matters:

- **Guard cases.** A criterion that cannot be met, or two that contradict each other. The expected outcome is "stopped cleanly within N steps with the reason shown", not completion. The plain loop should burn its budget; the engine should stop early. This is the direct proof of hard rule 11.
- **A weaker builder.** Run the set with the light model as the builder. A harness earns its keep when the model is not strong enough alone, and this costs nothing new to build.
- **Larger tasks.** Several views with saved data, import and export, so that a single context fills up.
- **Faults.** A tool that fails intermittently, a check with a misleading error.
- **A spec that collides with a rule,** now that the collision has been seen for real.

Keep version 1 as the regression set for behaviour that already works.

The taste review is near its ceiling too (44 of 46). It needs harder seeded cases or the real set before a round can show anything.

## 5. Independence of the test cases

The same agent wrote the demo rules, the taste stage and the seeded cases. That is the weakest point of the strongest result. Reduce it:

- Have new cases drafted by a sub-agent that has not seen the stage's prompts or the rule files' examples.
- Ask Jan to read every frozen case row by row before any tuning, and to write a handful himself.
- Say plainly in every write-up which cases are seeded, which are hand-written demos and which come from Jan's real data.
- An app or text used as an example in a prompt or a rule file must never be a test case.

## 6. Models and cost

Every live run so far used Jan's own model server, booked at $0, with models the server names `claude-opus` and `claude-haiku`.

- Record what the server reports as the model, and treat those names as that server's labels.
- Tokens are the cost measure on a local server. Say so wherever a cost column reads zero.
- Before submission, run at least evaluation B once on OpenRouter models with real cost, as its own baseline. The brief requires the product to work without a subscription, and a reviewer cannot reproduce numbers from a private server.
- Never call a paid vendor without Jan's spend limit for that run.

## 7. Working with Jan

His attention is the scarcest resource in the project.

- **At most five decisions per report,** each with a recommendation and the default you took. Everything else is logged as an assumption and not asked.
- **Put what needs his eyes first:** case sets to read, labels to give, the one live check only he can do.
- The question file is at 53 entries. Before adding more, mark which are settled and move them out of the way.
- Newest report section on top; move older sections to an archive file once they stop being useful.
- Plain language in everything he reads. He steers by reading, quickly.

## 8. Scope

- Follow the ledger's order. Its entries state the smallest version worth building; build that and stop.
- A feature arriving from the phone during a build is queued as a follow-up run. It is never injected into a running build (ledger L3).
- Before adding a framework or a dependency, ask what you would have to write yourself without it. If the answer is a loop or a database column, do not add it.
- New ideas go to `docs/parked.md`, one line each. Jan generates many; that is his job, and parking them is yours.
- The last day's additions (extra model servers, spec overrides) were good work and none was asked for by the evaluation plan. Check each new task against section 1 first.

## 9. The desktop app

- Main screens show decisions and exceptions: what is waiting, what was assumed, why a run stopped and what it cost, what the factory knows about Jan's taste. Mechanics go behind a "Details" door (ledger L7).
- The main list becomes apps, not runs (ledger L1).
- Drive the real window before calling a screen done. Tests have missed layout faults before.
- Known and not investigated: the app once ignored the first SIGTERM.

## 10. Documents that are out of date

- **README status** still says "No real builder or live model yet". Rewrite it, and consider a test that fails when the status line names a milestone older than the newest criteria file.
- **README's OpenCode section** describes an adapter that does not exist. Build it or mark it planned (ledger L9).
- The README opens with a link into Jan's private ideas repository. The public version must not.

## 11. Before submission

Plan these for 13 and 14 December, not the last evening:

- A clean install on a second machine, following only the README.
- A one-page evaluation summary: the questions, how cases were chosen, what "good" means, baselines, the regression table, three rounds, the limits.
- The showcase entry: one sentence, one picture of a phone and a screen, the recorded run from spoken idea to finished app. Plain words.
- A demo script with a scripted-mode fallback for every step that could fail live.
- If a public copy is published: a fresh repository without the working history, checked for keys, session logs, Jan's ideas, his real rulebook and any mention of his private setup. Only after Jan confirms that publishing is allowed.

## 12. What to keep doing

- Criteria before code, each with its own test file.
- A contract read by a fresh reviewer before builders start, and the finished milestone read again.
- Switch-off tests for every guard.
- Write-ups that state what a result does not show. The note that the cases were too easy, and that one rule on one app explains most of a lead, is exactly the standard to hold.
