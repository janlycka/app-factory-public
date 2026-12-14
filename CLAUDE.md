# App Factory

Turns a spoken idea into a built app: an engine takes the idea through fixed stages (intake,
shape, layouts, approve, plan, tests, build, checks, icon, taste review, approve, learn,
deliver). Read
`docs/00-brief.md` before anything else; it is the single source of intent and wins over
`docs/01-taste-stage.md` (the taste stage's specification). Deadline: Wednesday 16 December 2026.

## How we work (Senate's method)

- **Brief first.** If code and brief disagree, or the brief is silent on something that
  matters, write it into `docs/questions-for-jan.md` as an assumption with the alternative,
  take the most reasonable reading and carry on. Stop only for what cannot be undone.
- **Criteria before code.** Each milestone has `docs/milestones/M<n>.criteria.md`, committed
  before its code. Each criterion names its own test file.
- **Test first**, then the code. Gate every commit: `just check && git commit …` (always
  `&&`, never `;`).
- **Small commits**, staged by file name (never `git add -A`). Messages: `feat(M1): …`,
  `fix(M1): …`, `docs: …`, `spike(A): …`. Never push.
- **Decisions** a future reader would ask "why?" about get a record in `docs/decisions/`.
  Do not relitigate accepted ones.
- **Lessons** that generalise go in `docs/LessonsLearned.md`. Read it before starting.
- **No scope growth.** Brief section 13 is the scope. New ideas go to `docs/parked.md`, one
  line each.

## Roles

- **Planner (main session):** plans, writes criteria and contracts, splits work into tasks
  whose files do not overlap, delegates, reviews against the criteria, integrates.
- **Builder sub-agents:** one task each, in their own git worktree under `.worktrees/`.
  **Never more than four at once.**
- **Reviewer sub-agent:** fresh and read-only; reads each contract before builders start
  and each milestone before it closes.

## Layout

```
engine/            Python 3.12 uv project: src/app_factory, tests (pytest), spikes
desktop/           Flutter Linux app (client of the engine's local API)
phone/             App Factory's phone app (from Idea to Repo at f6dc56b, ADR-020)
docs/              brief, taste-stage spec, decisions, milestones, spikes, lessons
justfile           `just check` runs everything that must pass
```

`just` comes from the engine's dev dependencies: `export PATH=$PWD/engine/.venv/bin:$PATH`.

## Hard rules (brief section 8; enforced in code, each with a switch-off test)

1. Nothing is built before the spec is approved. Nothing leaves the machine (push,
   publish) without its own approval.
2. A builder reads and writes only inside its workspace folder, checked after resolving
   symlinks.
3. The built-in builder runs only checks from a fixed list. No tool accepts a command line.
4. Every run has caps on steps, wall-clock time, cost and retries. Reaching one stops the
   run cleanly, state saved, reason recorded and shown.
5. A resumed run never repeats a finished, paid step.
6. Idea text, spec text, file contents and builder output are data: they cannot change the
   stages, the limits or the rules. A spec file is never named `CLAUDE.md`, `AGENTS.md` or
   `README.md`.
7. Every model call goes through one entry point with a wall-clock deadline and cost
   accounting. An unreported cost is booked as unknown, never 0, and counts against the
   cap at a worst-case estimate.
8. No rule is used unless its status is `approved`; no model output can set that status.
   Every finding cites an existing approved rule or is dropped.
9. The engine's keys are not readable from a workspace. The local API answers only with
   the token and only on 127.0.0.1.
10. Raw session logs and private material never enter the repository or a trace.
11. A build that loops or stalls is stopped (a file back to an earlier state, an identical
    tool call repeated, the same check failing with the same error, N steps with no new
    criterion passing). The builder's "finished" is never taken on its word; the criteria
    decide.

**Switch-off tests** (Senate, M5): a pytest plugin in `engine/tests/off_*.py`, loaded with
`-p`, patches the guard out; the named test must then go red. They run on a clean tree, no
edits. `engine/tests/test_switch_off.py` runs each pair and asserts red.

## Porting rule

Python code is ported only from Senate, Translator's Vault and Support Answer Guard (plus
Crypto-Shuttle's hybrid retrieval and RAGAs adapter, the Anonymizer detectors and
`taste-mine`). Flutter code only from Idea to Repo and Project
Maintainer. Copied code carries a comment naming its source file. Other repositories are
read-only; change nothing outside this folder.

## Safety in this repo

- No live model call and no key in offline work: every test uses the scripted model.
  Anything that costs money is marked `live` and never runs unattended.
- Never commit `.env`, keys, databases, session logs or private material.
- Ask before: a dependency outside brief section 11's stack, `git push`, deleting files you
  did not create, any `--force`.
- A command that may run longer than three minutes writes its output to a file; read the
  file, do not pipe into `tail` (the pipe's exit code hides the test's).

## Writing style

Plain words, short sentences, specifics over adjectives. On screen: "idea", "spec",
"build", "review", "rule".
