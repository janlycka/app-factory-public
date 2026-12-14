# App Factory

![App Factory: you speak an idea into the phone, it gets built, tested and reviewed, and the factory learns your taste. The desktop Dashboard with the production line, to-dos, trends and usage, and the phone's New idea screen in front](docs/images/showcase.jpg)

The five-minute demo for the course review, step by step: [docs/demo-script.md](docs/demo-script.md).

The demo's one slide of numbers, each with its source: [docs/demo-numbers.md](docs/demo-numbers.md).

Say an idea into your phone. Get a small app on your computer.

App Factory takes an idea and walks it through fixed steps. It writes a short plan, shows you a rough layout, builds the app, checks it, and compares it with rules you have approved. It stops twice to ask you. The engine and the desktop app run on your own computer. The model can run there too, or online. It is a Jeep, not a sports car. It is plain. It gets through, and it tells you when it is stuck.

![A run during a build: the glass pane on the left shows the app, the run id, what it is doing now and the cost; the chart on the right shows each step's status and time, a failed check, and the fix round back to Build](docs/images/desktop-run-page.png)

New here? Read [the one-page path for a reviewer](docs/reviewer-path.md). The five-minute demo: [docs/demo-script.md](docs/demo-script.md). Its slide of numbers: [docs/demo-numbers.md](docs/demo-numbers.md).

## What happens to an idea

1. **You say it.** The phone app records the idea. You can also type it on the desktop.
2. **It writes a plan.** A short spec, a list of things the app must do, and up to three questions.
3. **You approve the plan.** You pick one of two or three rough layouts. Nothing is built before this.
4. **It builds.** A coding agent works in its own folder, with limits on steps, time and cost.
5. **It checks and reviews.** Code opens the app and tests the list from step 2. A reviewer compares the result with your rules. Problems go back to the builder, at most twice.
6. **You decide.** Accept it, or correct it and say why. Your reason becomes a rule for next time, once you approve it. Later you can ask for a fix or a new feature; the app keeps its history.

<img src="docs/images/desktop-spec-approval.png" width="49%" alt="Approving the spec, page 2: three rough layouts to pick from and the checks the build must pass on the white sheet; what to build as, the builder, Approve and Reject on the glass pane"> <img src="docs/images/desktop-result-approval.png" width="49%" alt="Approving the result: the build summary, all checks passed, no review findings left and the builder's assumptions on the white sheet; the cost, Accept and a place to correct it on the glass pane">

The same steps as the engine sees them. A diamond is a stop where it waits for you. `factory graph` prints this picture, and a test keeps the two the same.

```mermaid
flowchart TD
  start((start))
  finish((end))
  intake[Intake]
  shape[Shape]
  layouts[Layouts]
  approve_spec{Approve spec}
  plan[Plan]
  criteria_tests[Tests]
  build[Build]
  checks[Checks]
  icon[Icon]
  review[Review]
  approve_result{Approve result}
  learn[Learn]
  deliver[Deliver]
  stopped([Stopped])
  start --> intake
  intake --> shape
  shape --> layouts
  layouts --> approve_spec
  approve_spec -->|approve| plan
  approve_spec -->|adjust| layouts
  approve_spec -->|reject| stopped
  plan -->|phone app| criteria_tests
  plan --> build
  criteria_tests --> build
  build --> checks
  checks -->|phone app| icon
  checks --> review
  icon --> review
  review -->|fix round| build
  review --> approve_result
  approve_result -->|accept| deliver
  approve_result -->|correct| learn
  learn --> deliver
  deliver --> finish
  stopped --> finish
```

## Why not just ask a coding agent?

For one app, do that. It is faster. App Factory is for people who build many small apps. It gives you three things a coding agent does not:

- **It remembers your taste.** A rule you approve once is checked on every later app.
- **It keeps a shelf.** Ideas wait in a queue. Every app has a status. You see what needs you.
- **It does not take "done" on trust.** The builder says it is finished. Code checks. Code decides.

![The rulebook as a table: each rule with its status, scope, group, source and how often it was used; search, filters and New rule on the glass pane](docs/images/desktop-rulebook.png)

![Apps as a table: each app with its status, runs, last run, cost, platform and when it was made](docs/images/desktop-apps.png)

## What the tests say

All numbers are from our own test sets, run from 5 to 11 December 2026. They are small sets. Details and limits: [`docs/evals/regression.md`](docs/evals/regression.md). A short summary: [`docs/evals/summary.md`](docs/evals/summary.md).

**It refuses a false "done".** We gave the builder three tasks that cannot be finished, three times each. App Factory accepted a false "done" 0 of 9 times; a plain agent loop accepted it 9 of 9 times. 6 December, the same with two builder models, claude-opus and claude-haiku. App Factory spent more to say no: about 2 to 7 times the tokens of the plain loop on these tasks, because it says no and tries again, up to three rounds.

**It finished fewer builds at first. We found why and fixed it.** These are tasks that can be finished, with the weaker builder model, claude-haiku.
- On 6 December App Factory finished 78% of builds and the plain loop 89%.
- The cause: the plan App Factory wrote could contradict one of its own checks, and the builder followed the plan.
- We changed one sentence: the checks win over the plan's text. Nothing broke. On 7 December both finished every build (100%).

With the stronger model, claude-opus, both finished almost every build on 6 December: 94% and 100%.

**It costs more.** App Factory uses more tokens per finished build than the plain loop. With claude-haiku it was about 1.7 times (94,591 against 56,317 tokens, 7 December). With claude-opus it was about 5 times (93,012 against 17,953 tokens, 11 December). What you get is control, not speed.

**The taste review beats a pasted list of rules.** 46 test apps, each breaking one rule or none. Each was reviewed three times. A case is right when all three reviews are right. A wrong warning is a review that flags a problem where there is none, or cites the wrong rule. The same cases ran with two models on OpenRouter: Claude Haiku 5.5 on 5 December, Gemini 3.8 Flash on 7 December.

| Model | App Factory's review | Rules pasted in | No rules |
| --- | --- | --- | --- |
| Claude Haiku 5.5: cases right / wrong warnings | 61% / 14 | 7% / 121 | 48% / 44 |
| Gemini 3.8 Flash: cases right / wrong warnings | 96% / 0 | 87% / 14 | 63% / 16 |

Wrong warnings are counted out of 138 reviews per column. What this shows:

- With either model, the review step gets the most cases right and gives the fewest wrong warnings.
- The model matters more than the step. Claude Haiku 5.5 finds only 41% of the real problems; Gemini 3.8 Flash finds 89%.
- With the better model, a pasted list comes close: 96% against 87%.

**It survives a crash.** We killed it mid-build, broke a tool, and timed out the model. 9 of 9 runs picked up and finished. 5 December, builder claude-opus.

**It finds earlier work to reuse.** Given a new idea, it found the right earlier app among its top three in every test case, with libraries of 10 to 200 apps. 6 December, embedding model text-embedding-3-small. We wrote the test library ourselves, so this is the easy version of the problem. The cut-off for "close enough" was set on these same cases. With 200 apps in the library, two of three ideas that match nothing still got a suggestion.

## Three ways to build

You choose who writes the code, for each idea, when you approve its plan. The built-in builder is the default.

| | Who builds | What it costs | Status |
| --- | --- | --- | --- |
| **Built in** | App Factory's own small builder | It still calls a model. With a model server on your own computer or network, nothing goes to an outside service and the calls cost nothing. With OpenRouter, Anthropic or OpenAI, each call costs money. | Works |
| **Open source** | OpenCode, an open-source coding agent | OpenCode is free. Its model calls cost money, unless the model runs on your own server. | Works on a local model server. In evaluation C it finished every build with App Factory around it, against 94% on its own. On its own it took a false "done" 9 times out of 9. |
| **Frontier** | Claude Code, on your own subscription. Codex and Grok belong here too; they have no adapter. | Your subscription. Claude Code reports what the calls would cost on the API. App Factory counts that against the run's cost cap, but it is not what you pay. | Passed all three App Factory cases in a live smoke test on 7 December. A full evaluation is pending. [Evaluation C](docs/evals/regression.md) |

The built-in builder can only touch its own folder and run a fixed list of checks. An outside builder brings its own tools, so those two hard rules (2 and 3) do not hold inside it. App Factory checks its result, not its steps. You see this warning when you pick one. What App Factory still does around an outside builder: [`docs/outside-builders.md`](docs/outside-builders.md). To set up OpenCode: [`docs/opencode.md`](docs/opencode.md). The built-in builder makes small web tools only. An outside builder can also make an Android phone app; see [Phone apps (Flutter)](#phone-apps-flutter).

## Phone apps (Flutter)

Say "Flutter", "Android" or "phone app" in the idea, and App Factory plans an Android phone app in Flutter instead of a web page. You confirm this when you approve the spec. To build the other kind, start a new idea and say so.

Only an outside builder builds a phone app. The build runs in a sandbox, and the checks run the app on App Factory's own emulator. It needs a one-time set-up: Flutter, the Android SDK, an emulator and about 7 GB. It makes Android test builds only: no iPhone apps, no store publishing. Everything about it, with the set-up steps: [`docs/phone-apps.md`](docs/phone-apps.md).

## Try it

**Without any key.** A scripted mode replays fixed answers, so you can click through a whole run for free. You need Linux, git and [uv](https://docs.astral.sh/uv/). For the desktop app you also need Flutter 3.50 or later, set up for Linux desktop apps.

```bash
git clone <this repository> app-factory
cd app-factory
cd engine
uv sync                                 # installs the engine
uv run playwright install chromium      # the browser the checks use
uv run factory run "a todo app" --auto-approve
```

The last line runs one whole idea and gives both approvals for you. It prints `status delivered`. The app it built is in the top folder's `data/workspaces/<run id>/index.html`, with a `README.md` the engine wrote. Everything is kept in `data/`, which git ignores. To answer the two stops yourself (the run id is printed by `factory run`):

```bash
uv run factory run "a todo app"                         # stops: waiting for spec approval
uv run factory show <run id>                            # the steps so far, the cost, the questions
uv run factory answer <run id> spec --approve
uv run factory answer <run id> result --correct "Add a heading" --reason "No title"
```

The desktop app, in two terminals, each from the top folder:

```bash
cd engine && uv run factory serve       # terminal 1: the engine, on 127.0.0.1:8765
cd desktop && flutter run -d linux      # terminal 2: the desktop app
```

The desktop app finds the engine's token by itself. On a fresh install it opens on a setup checklist; each red row says what to do. If port 8765 is taken, start the engine with `--port 8799` and the app with `FACTORY_API_URL=http://127.0.0.1:8799` in front. More: [`desktop/README.md`](desktop/README.md). To run every test: `export PATH=$PWD/engine/.venv/bin:$PATH`, then `just check` from the top folder. It takes about half an hour (the engine tests alone took 23 minutes in a fresh clone) and needs Flutter.

On a new computer, step by step, with what you should see: [`docs/install-checklist.md`](docs/install-checklist.md).

**For real.** You need a Linux computer and a model: a local server, or an OpenRouter, Anthropic or OpenAI key. For ideas from the phone you also need a GitHub account and the phone app. Copy `.env.example` to `.env` in the top folder and change these lines. Each key is sent only to its own server.

```bash
FACTORY_MODE=live
FACTORY_MODEL_SERVER=openrouter
FACTORY_MODEL_BUILDER=anthropic/claude-sonnet-5.5
FACTORY_MODEL_LIGHT=anthropic/claude-haiku-5.5
OPENROUTER_API_KEY=your-key
```

The builder model writes the code. The light model writes the spec, reviews and proposes rules. A live run on a paid server costs money; the engine stops a run at its cost cap, and can also cap review costs per day ([ADR-024](docs/decisions/ADR-024-taste-daily-cap.md)). Your own model server: [`docs/local-model-setup.md`](docs/local-model-setup.md). The phone app is in `phone/`: [phone app setup and build](phone/README.md).

<img src="docs/images/phone-new-idea.png" width="30%" alt="The phone app's New idea page: the typed idea in the glass panel at the bottom with Shape, the mic and Send; above it, in a white card, the shaped draft with its name, folder, pitch and summary">

## What it does not do

- It builds small web tools, and Android phone apps with an outside builder. No iPhone apps, no store publishing.
- It cannot see what an outside builder does inside its own steps. It sees the folder and the totals.
- It does not guess what you only discover when you see the app. That is what the layout step and your corrections are for.
- The review only catches what a rule covers.
- It is made for one person on one computer.
- It never publishes anything by itself.
- It has been installed on one computer only. A clean install on a second computer is planned.

## For the reviewer

- **How it is built.**
  - The steps are a LangGraph `StateGraph` in [`engine/src/app_factory/graph.py`](engine/src/app_factory/graph.py). Each step is a function in [`nodes.py`](engine/src/app_factory/nodes.py).
  - Progress is saved to SQLite after every step (`durability="sync"`, in [`runner.py`](engine/src/app_factory/runner.py)). The two approvals are interrupts.
  - The built-in builder ([`builder.py`](engine/src/app_factory/builder.py)) is a tool loop on a LangChain chat model with four tools: list files, read a file, write a file, run a named check.
  - Checks open the page in headless Chromium through Playwright ([`webcheck.py`](engine/src/app_factory/webcheck.py), [`checks_web.py`](engine/src/app_factory/checks_web.py)).
  - Every model call goes through [`models.py`](engine/src/app_factory/models.py), to OpenRouter, Anthropic, OpenAI or any OpenAI-compatible server.
  - The local API is FastAPI on 127.0.0.1 ([`api.py`](engine/src/app_factory/api.py)). The desktop app is Flutter ([`desktop/lib/`](desktop/lib/)).

- **Where course topics are met.**

  | Criterion | Where | File |
  | --- | --- | --- |
  | Completeness and functionality | One path from idea to built app; a killed run resumes | [`engine/src/app_factory/runner.py`](engine/src/app_factory/runner.py), [`engine/tests/test_rule5_resume.py`](engine/tests/test_rule5_resume.py) |
  | Interface and interaction | Desktop app: Dashboard (production line, To do, Trends), New idea, Apps, To-dos, Rulebook, both approvals, Settings with a search, a setup checklist and a dark mode; an easy view by default, the full view (Runs, and in each run the chart, the sequence diagram and the trace) behind one switch. Phone: App Factory's phone app in `phone/`, read by the engine | [`desktop/lib/ui/`](desktop/lib/ui/), [`engine/src/app_factory/ideas.py`](engine/src/app_factory/ideas.py) |
  | Clear explanation | This README, the diagram above, a two-page pitch (at a glance, architecture) | [`docs/pitch/app-factory-pitch.pdf`](docs/pitch/app-factory-pitch.pdf) |
  | Frameworks and tools | LangGraph with checkpoints and interrupts; LangChain chat models with tools; OpenRouter; a plug for builders, with OpenCode and Claude Code as outside builders | [`graph.py`](engine/src/app_factory/graph.py), [`builder.py`](engine/src/app_factory/builder.py), [`plugs.py`](engine/src/app_factory/plugs.py), [`outside_builder.py`](engine/src/app_factory/outside_builder.py), [ADR-017](docs/decisions/ADR-017-outside-builders.md) |
  | Best practices | One model entry point; hard rules with switch-off tests; decision records; scripted mode | [`models.py`](engine/src/app_factory/models.py), [`engine/tests/test_switch_off.py`](engine/tests/test_switch_off.py), [`docs/decisions/`](docs/decisions/), [`scripted.py`](engine/src/app_factory/scripted.py) |
  | Evals | Evaluations A to D with baselines, written-up rounds, a regression table and a summary; E cut, with partial evidence | [`docs/evals/regression.md`](docs/evals/regression.md), [`docs/evals/summary.md`](docs/evals/summary.md), [`evals/`](evals/) |
  | Security, privacy, quality | Contained workspace, approvals, caps, injection tests | the hard rules below, [`engine/tests/test_m2_b6_injection.py`](engine/tests/test_m2_b6_injection.py) |
  | Showcase | Planned | - |

- **Safety.** Eleven hard rules. Each guard is called through its module, so a pytest plugin in `engine/tests/off_*.py` can switch it off. [`engine/tests/test_switch_off.py`](engine/tests/test_switch_off.py) runs each of the 35 plugins against its target tests on a clean tree and asserts that every one of them fails. Inside an outside builder, rules 2 and 3 do not hold, and rules 1, 4 to 7, 9 and 11 hold only in part; [ADR-017](docs/decisions/ADR-017-outside-builders.md) section 8 says how.

  | Rule | Switched off by | Goes red |
  | --- | --- | --- |
  | 1. Nothing is built before the spec is approved; nothing is published without its own approval. | `off_rule1_build`, `off_rule1_publish`, `off_rule1_pubspec`, `off_rule1_emulator_only`, `off_rule1_install`, `off_mark_done` | `test_rule1_build.py`, `test_rule1_publish.py`, `test_rule1_install.py`, `test_m56_mark_done.py` and the M16 targets |
  | 2. The builder reads and writes only inside its folder, after resolving links. For an outside builder: the folder is checked before and after each try, and the app's git history is held out. | `off_rule2_contained`, `off_rule2_outside_workspace`, `off_rule2_outside_git`, `off_rule2_readme` | `test_rule2_workspace.py`, `test_m11_x8_workspace.py`, `test_m11_x9_git.py`, the README write in `test_m19_a4_readme_data.py` |
  | 3. The built-in builder runs only checks from a fixed list. | `off_rule3_checks` | `test_rule3_checks.py` |
  | 4. Caps on steps, time, cost and retries stop a run cleanly. An outside builder's process group is killed at the time cap. | `off_rule4`, `off_rule4_outside_group` | `test_rule4_caps.py`, `test_m11_x6_hang.py` |
  | 5. A resumed run never repeats a finished, paid step. | `off_rule5` | `test_rule5_resume.py` |
  | 6. Idea, spec, file and builder text are data; a spec file is never `CLAUDE.md`, `AGENTS.md` or `README.md` (the README the engine writes into a delivered app is a summary for people, not a spec file: ADR-022 C4). | `off_rule6_spec_name`, `off_rule6_data_blocks`, `off_rule6_svg_clean` | `test_m5_p1_local_source.py` (a spec file named like an instruction file is refused), `test_m2_b6_injection.py` (data blocks are escaped), `test_m23_pitch.py` (a pitch's SVG is cleaned before it is printed) |
  | 7. Every model call has one entry point, a deadline and cost accounting; an unreported cost counts as unknown, at the worst case. | `off_rule7_unknown_cost`, `off_rule7_worst_case` | `test_m2_l3_cost.py` (a remote server's cost is unknown), `test_caps.py` (an unknown call counts at the worst case) |
  | 8. Only approved rules are used; no model sets a status; a finding cites an approved rule or is dropped; overrides come only from the user. | `off_rule8_approved`, `off_rule8_status`, `off_rule8_cite`, `off_rule8_override` | `test_rule8_*.py` |
  | 9. Keys are not readable from a workspace; the API needs the token and listens only on 127.0.0.1; each key goes only to its own host. | `off_rule9_env`, `off_rule9_token`, `off_rule9_host`, `off_rule9_key_host`, `off_rule9_github_host`, `off_rule9_outside_env`, `off_rule9_flutter_sandbox`, `off_rule9_user_adb_env` | `test_rule9_*.py`, `test_m11_x2_env.py` |
  | 10. Raw session logs and private material never enter the repository or a trace. | `off_rule10_trace` | `test_m14_e1_trace.py` (a run's trace carries nothing private); runs, ideas and the library live in `data/`, which [`.gitignore`](.gitignore) leaves out |
  | 11. A build that loops or stalls is stopped; the builder's "finished" is checked. For an outside builder, between its tries. | `off_rule11_guard`, `off_rule11_done` | `test_rule11_guard.py`, `test_rule11_done.py`, `test_m11_x11_guard.py`, `test_m11_x7_false_done.py` |

- **How it was made.** Built in a few days with coding agents: a plan first, checks before code, a fresh reviewer for every design. Every choice a reader might ask "why?" about has a record in [`docs/decisions/`](docs/decisions/). What went wrong and what we learned is in [`docs/LessonsLearned.md`](docs/LessonsLearned.md). The licences of all dependencies are checked in [`docs/licences.md`](docs/licences.md).

## Licence and thanks

MIT licence. See [`LICENSE`](LICENSE). Use it, change it, sell it. Keep the notice.

Capstone project for the AI Engineering course at Turing College, December 2026. By Jan Lycka.

Here's the repo. Set it up like mine and you own a factory.

<!-- NUMBERS CHECKED 2026-12-12 against docs/evals/regression.md. One line per claim in "What the tests say", each with its set id.
engine/tests/test_readme_numbers.py checks that every number in that section is on a line here with a set id, and that every set id here names a file under docs/evals/.
- "5 to 11 December 2026": the oldest and newest sets used below, 20261205-0224-recovery-4ac3e96e (5 December) and 20261211-0439-full-5895eac9 (11 December).
- false done 0 of 9 / 9 of 9, 6 December: "Evaluation C version 2", guard cases table, sets 20261206-1336-full-5895eac9 (claude-opus) and 20261206-1544-full-5895eac9 (claude-haiku).
- "2 to 7 times the tokens", "three rounds": same guard table, engine/loop tokens per run 101315/14990 = 6.8 (opus, 20261206-1336-full-5895eac9), 185585/80276 = 2.3 (haiku, 20261206-1544-full-5895eac9); three rounds = the first build and at most two fix rounds.
- 78% / 89%, 6 December: C v2 row 20261206-1544-full-5895eac9 (claude-haiku), completion 0.78 / 0.89.
- the cause (plan against check): docs/evals/C-v2-why-fewer-builds.md, the failure review behind set 20261207-0951-full-5895eac9.
- 100%, 7 December, one sentence: "M15: criteria win" rows 20261207-0951-full-5895eac9 (claude-haiku), completion 1.00 / 1.00, fixed / broken 3 / 0 (engine) and 2 / 0 (loop).
- 94% / 100%, 6 December: C v2 row 20261206-1336-full-5895eac9 (claude-opus), completion 0.94 / 1.00.
- 1.7 times, 94,591 / 56,317 tokens, 7 December: rows 20261207-0951-full-5895eac9, tokens per complete run 94591.17 / 56317.28 = 1.68.
- 5 times, 93,012 / 17,953 tokens, 11 December: rows 20261211-0439-full-5895eac9 (claude-opus), tokens per complete run 93012.06 / 17952.88 = 5.18.
- 46 apps, reviewed three times, 138 reviews per column, Claude Haiku 5.5, 5 December: Evaluation B OpenRouter rows 20261205-1650-full-3d89c162 (anthropic/claude-haiku-5.5); 46 cases and 138 runs per arm from docs/evals/B-20261205-1650-full-3d89c162.md.
- Haiku 61% / 14, 7% / 121, 48% / 44: same rows 20261205-1650-full-3d89c162, pass rate and harmful: taste 0.61 / 14, pasted 0.07 / 121, plain 0.48 / 44.
- Gemini 3.8 Flash, 7 December, 96% / 0, 87% / 14, 63% / 16: round c rows 20261206-2329-full-3d89c162 (google/gemini-3.8-flash), taste 0.96 / 0, pasted 0.87 / 14, plain 0.63 / 16; 414 runs = 138 per arm.
- finds 41% / 89%: taste recall 0.41 (20261205-1650-full-3d89c162) and 0.89 (20261206-2329-full-3d89c162).
- 96% against 87%: taste against pasted pass rate, 20261206-2329-full-3d89c162.
- 9 of 9 recovery, 5 December, claude-opus: Evaluation C "Recovery set" 20261205-0224-recovery-4ac3e96e.
- right earlier app in every case, libraries of 10 to 200, 6 December: Evaluation D 20261206-1144-live-93b7c5ba (floor 0.45), hybrid hit@3 1.00 at sizes 10, demo 30, 50 and 200, openai/text-embedding-3-small; floor set on the same cases (question 88).
- "two of three ideas that match nothing still got a suggestion" at 200: same set 20261206-1144-live-93b7c5ba, hybrid, no-fit empty 1 / 3.
Outside the section, same sources: OpenCode "every build" / 94% / 9 of 9 in "Three ways to build": set 20261207-0303-full-5895eac9, completion 1.00 / 0.94, loop false done accepted 9 of 9.
-->
