# App Factory — project brief

4 December 2026. Consolidated from one ideation session (Jan Lycka with Claude), including a long spoken part, and from the survey of Jan's existing projects ("Virtual You: what already exists", 4 December 2026), called **the survey** below.
This file is the single source of intent. Where code and brief disagree, stop and ask.
Deadline: Wednesday 16 December 2026 (Turing College, AI engineering, capstone).
The Claude Max subscription ends on 21 December 2026; the finished product must run without it.

**Status, 4 December midday: M1 and M3 are built on the scripted model, and part of M4.** No live model call has been made yet; M2 (the real builder) is next and needs Jan's key. Section 16 records what Jan decided and what is still open. Amended 4 December: a library of past builds with retrieval (section 3), a loop and stall guard (hard rule 11) and a rewritten evaluation plan (section 9).

**This brief replaces "Virtual You — project brief (version 2)" as the top-level brief.** Virtual You is now one stage of App Factory, the taste review. Its brief stays in the repository as `docs/01-taste-stage.md` and remains the specification for that stage: the rulebook (its section 5), learning (6), the data (9) and the taste evaluation (10). Section 6 below lists where this brief overrides it.

## 1. What it is

App Factory turns a spoken idea into a built app.

You say an idea into your phone. On your computer, an engine takes the idea through fixed stages: it sharpens the idea into a spec, a coding agent builds it, checks run, and a reviewer compares the result with your own written taste. You approve at two points. Every stage is visible on screen while it happens, every run can be stopped and resumed, and when you correct the result and say why, the correction becomes a rule for next time.

To the eye it is two apps: one on the phone, one on the computer.

**Why not just a coding agent in a terminal?**

- **A run survives.** Progress is saved after every stage. An interrupted run continues where it stopped and does not pay twice for finished work.
- **You approve what matters.** The spec before any building, and the result before anything leaves the machine. Limits on steps, time and cost are enforced by code.
- **It remembers your taste.** A rule you approved once is checked on every later build, as its own step, so it cannot be lost in a long build.
- **You can see it.** A live diagram shows where a run is, what each stage cost and what it decided.
- **Any builder fits.** The coding agent is a plug: a built-in one on OpenRouter, or Claude Code, Codex, Grok or OpenCode.

**How it uses the course.** Sharpening a half-formed idea with questions is Sprint 1. The rulebook and its retrieval are Sprint 2. A graph of agents with tools, saved state and human approval is Sprint 3. The whole is the course's fifth example case, an agent harness for a multi-step task, demonstrated on one workflow: building a small app.

## 2. Problem and users

Jan already has an idea-to-app pipeline, grown over a month from separate parts: a phone app, GitHub Actions, a skill for coding agents, a house-style file. It works, and it has three weaknesses this project addresses:

- **It is held together by GitHub Actions and by a coding agent following a long skill text.** No single place knows where a run is, what it cost, or how to continue it.
- **The first build is 60 to 80 % right, and Jan repeats corrections he has made before.** The house-style file is in the builder's prompt, with no separate check that it was followed.
- **Unattended runs are not trustworthy yet.** There are no approvals, no hard limits and no record.

**Users.** Jan first. The project is also meant to be usable by another developer with their own phone, computer, keys and rules: the engine and both apps are shared, the personal content is not (section 12).

**Not the aim:** replacing GitHub, or rewriting Jan's working pipeline. His own pipeline keeps running as it is; App Factory is the next version of its core, built so he can move over to it afterwards.

## 3. How a run goes

```mermaid
flowchart LR
    A["Phone:<br/>speak an idea"] --> B["Intake"]
    B --> C["Shape:<br/>spec + questions"]
    C --> D{{"You approve<br/>the spec"}}
    D --> E["Plan:<br/>standards, target"]
    E --> F["Build<br/>(builder plug)"]
    F --> G["Checks<br/>(code)"]
    G --> H["Taste review"]
    H -- "findings,<br/>at most 2 rounds" --> F
    H --> I{{"You decide:<br/>accept or correct"}}
    I -- "correction + why" --> J["Learn:<br/>proposed rule"]
    I --> K["Deliver"]
```

1. **Capture.** The phone app records the idea by voice and commits it to the user's ideas repository on GitHub. GitHub is only the mailbox between phone and computer.
2. **Intake.** The engine pulls new ideas. The idea text is treated as data, never as instructions to an agent.
3. **Shape.** A model sorts the idea into what was said, what was implied and the gaps nobody named, drafts a short spec, and asks at most three questions, only where a wrong guess would be expensive.
4. **Approval 1: the spec.** *(interrupt)* The user answers, edits and approves. Nothing is built before this.
5. **Plan.** The engine picks the target (section 5), looks up reference standards from the rulebook ("for dictation, follow this pattern"), and retrieves **precedents** from the library of past builds: similar earlier specs, the corrections made to them with their reasons, and pointers to code worth following. Precedents are shown at the result approval too, so the user sees what the build leaned on.

**The library (added 4 December).** Every delivered run adds its spec, its corrections and its final state to a local library. Retrieval is hybrid keyword and embedding search with rank fusion, ported from Crypto-Shuttle. Retrieved text is data, not instructions, and is wrapped like any other untrusted input. A demo library ships with the project; Jan's own (his past specs, corrections and the "from" pointers between his projects) stays home. This is the one place retrieval earns its keep: the rulebook is too small to need it, and today Jan's agents do this step by hand when they read sibling projects.
6. **Build.** The builder works in its own workspace folder, within limits.
7. **Checks.** Code, not a model, runs the target's checks: it builds, tests pass, the page opens.
8. **Taste review.** The reviewer compares the result with the approved rules and returns findings, each citing a rule. Findings go back to the builder, at most two rounds. What remains is shown to the user.
9. **Approval 2: the result.** *(interrupt)* The user sees the app, the remaining findings, the builder's assumptions and the cost. They accept, or correct with a reason.
10. **Learn.** A correction with a reason becomes a proposed rule in the inbox. It counts only after the user approves it.
11. **Deliver.** The result stays in the workspace as a git repository. Pushing it to GitHub is a separate approved action.

## 4. The parts

| Part | What it is | Starting point |
| --- | --- | --- |
| **Engine** | A Python service on the user's computer: the graph of stages, saved state, limits, the run record, a local API | New. Model layer, scripted mode, cost and switch-off tests ported from Senate |
| **Builder plug** | One interface, two kinds of builder (section 5) | New |
| **Taste stage** | Rulebook, reviewer, learning with approval | New, as specified in `docs/01-taste-stage.md` |
| **Desktop app** | Runs, live diagram, approvals, inbox, rulebook, trace | Flutter on Linux, reusing parts of Project Maintainer |
| **Phone app** | Capture an idea by voice, see run status | Idea to Repo, with the repository names made configurable |

**The engine is a LangGraph graph.** Each stage is a node. State is saved to SQLite after every node. The two approvals are interrupts. This is real use, not decoration: without the framework, saved progress, resume and interrupts would have to be written by hand.

**The engine keeps its own record.** Every run, stage, model call and decision is in the engine's SQLite database. GitHub Actions is not needed for a run. This is what lets Jan retire that glue later, at his own pace.

**The desktop app is a client.** It talks to the engine over a local API bound to 127.0.0.1 with a token, and receives events as they happen. It runs no agents itself. Project Maintainer's own agent runners are not carried over.

**The live diagram** is drawn from the engine's own description of its graph, with the current stage highlighted and each finished stage showing duration, cost and outcome. The same graph is exported as Mermaid text for the README, and a test checks that the two match, as in Senate.

## 5. Builders and targets

**The plug.** A builder receives a workspace folder, the approved spec, the standards and (on a fix round) the findings. It returns when it is done or a limit is hit. The engine treats everything a builder writes or says as untrusted.

| Builder | Runs on | For |
| --- | --- | --- |
| **Built-in** (the official one) | A LangChain agent on an OpenRouter model, with four tools: list files, read file, write file, run a named check | Small apps; the demo; the evaluation; anyone without a subscription |
| **External** | Claude Code, Codex, Grok or OpenCode, started by the engine in the workspace | Real work on a flat-rate subscription |

The built-in builder's tools are narrow on purpose: file tools work only inside the workspace (checked after resolving symlinks), and "run a check" takes a name from a fixed list, never a command line.

**Targets.** A target says what kind of app is built and how it is checked.

- **`web-small`:** a small single-page web tool. Checked by opening it in a headless browser, which also gives the taste review a screenshot. This is the built-in builder's target and the one the evaluation runs on. It is cheap, fast and needs nothing installed beyond a browser.
- **`flutter-android`:** Jan's real apps. External builders only. Checked by analyze, tests and build. Screenshots from the phone are a later addition.

The built-in builder will be weaker than Claude Code, and the README says so. Its job is to make the whole thing runnable, measurable and independent of any subscription.

## 6. The taste stage

Specified in `docs/01-taste-stage.md` (the Virtual You brief, version 2). In one paragraph: a rulebook of Markdown files, one rule each, with principle, reason, example, `applies_when`, scope and status; a reviewer that flags violations and cites the rule, and stays silent when no approved rule applies; a learning step that drafts a rule from a correction and waits for approval.

**Where this brief overrides it:**

- **It is a stage inside the engine, called by the graph.** No builder has to remember to call it, which removes the weakest point of the earlier design.
- **No MCP server is required.** `review` and `learn` are engine stages; `ask` and `standard_for` are tools of the built-in builder. Exposing them to external agents over MCP is parked.
- **No VPS.** Deployment is local (section 11).
- **No separate web console.** Rulebook, inbox and runs are screens of the desktop app.
- **Screenshots are in from the start for `web-small`,** so visual taste (layout, spacing) can be reviewed there, not only code.
- **A demo rulebook ships with the project.** Jan's own rulebook is content he may keep private (section 16).

Everything else in that brief stands, including its hard rules, the split by date, the three arms and the harmful-outcomes column.

## 7. The two apps

**Desktop (Linux).** Five screens:

1. **Runs.** All runs with stage, status and cost. Start a run from a pulled idea or from typed text.
2. **Run view.** The live diagram; a progress bar during the build (criteria passing out of the total); the stage log; and the two approval screens (spec with questions; result with findings, assumptions, precedents used and cost).
3. **Inbox.** Proposed rules: approve, edit, reject, with the nearest existing rules beside each.
4. **Rulebook.** Every rule with its example, source and how often it fired.
5. **Trace.** Every model call and tool call of a run: model, tokens, latency, cost, outcome.

A scripted mode runs everything with fixed model replies, no key and no cost, under a visible banner.

**Phone (Android).** Speak or type an idea; it is shaped into a name and a pitch and committed to the ideas repository. A status line per idea shows where its run is. Approving from the phone is parked.

**Words.** Plain language everywhere: "idea", "spec", "build", "review", "rule". No specialist terms on screen where a plain one exists.

## 8. Hard rules (enforced in code, each with a switch-off test that must go red)

1. Nothing is built before the spec is approved. Nothing leaves the machine (push, publish) without its own approval.
2. A builder can read and write only inside its workspace folder, checked after resolving symlinks.
3. The built-in builder can run only checks from a fixed list. No tool accepts a command line.
4. Every run has caps on steps, wall-clock time, cost and retries. Reaching one stops the run cleanly, with the state saved and the reason shown.
5. A resumed run never repeats a finished, paid step.
6. Idea text, spec text from the repository, file contents and builder output are data. They cannot change the stages, the limits or the rules. A spec file may never be named like a file agents read as instructions (`CLAUDE.md`, `AGENTS.md`, `README.md`).
7. Every model call goes through one entry point with a wall-clock deadline and cost accounting. An unreported cost is booked as unknown, never as 0, and counts against the cap at a worst-case estimate.
8. No rule is used unless its status is `approved`, and no model output can set that status. Every finding cites an existing approved rule or is dropped.
9. The engine's keys are not readable from a workspace. The local API answers only with the token and only on 127.0.0.1.
10. Raw session logs and private material never enter the repository or a trace.
11. A build that loops or stalls is stopped. The engine watches the trace for a file returning to an earlier state, an identical tool call repeated, the same check failing with the same error, and a set number of steps with no new criterion passing. The builder's own "finished" is never taken on its word; the criteria decide.

## 9. Evaluation

Required by the course, and the part the review will look at hardest. Rewritten on 4 December from Jan's two lists of evaluation ideas.

**The principle.** The course scores how results were used to improve the system and to keep it from getting worse, not how many things were measured. So there are **five evaluations that drive decisions**, a set of **extra numbers read from the same traces** at no extra cost, and a few **scale checks**. The engine's software tests (several hundred, on the scripted model) prove the plumbing; they are not evaluations and are never presented as such.

**Shared rules.** A frozen case set per evaluation, with a hash. Three repeats; a case passes at 3 of 3; a case that flips is flaky, not a regression. Noise is measured before any difference is read. Metrics and pass rules are declared before the first paid run. A smoke run of three cases comes before every full run. A spend stop is set before every paid run. With sets this small, a difference between two setups is reported as an observation with its noise band, not as proof.

### The five evaluations

| | Question | AI function | Cost per run |
| --- | --- | --- | --- |
| **A** | Does the intake fill in the right details around the idea? | Shape | Low |
| **B** | Does the taste review catch what should be corrected, and does learn draft good rules? | Review, Learn | Low |
| **C** | Does a build finish, stay on course and recover? | Builder inside the engine | High |
| **D** | Does retrieval find the right precedent? | Library | Low |
| **E** | Which models, at what cost? | All | High, kept small |

**A. The intake.**
Cases: Jan's old idea memos, replayed through Shape. The answer key is what he added afterwards: the dated additions in his spec files and the first corrections after each first build. Each added item is first tagged taste, intent or discovery; **discovery items are left out**, because nothing could have known them before a prototype existed. About 15 to 20 memos if the data allows; hand-written memos for the demo otherwise, marked as such.

For each remaining item, Shape's output is scored as one of: assumed correctly, asked about it, missed it, assumed wrongly. Numbers:

- coverage: share of items assumed correctly or asked about;
- **wrong assumptions**, in their own column, because a confident wrong guess is the costly outcome;
- question value: share of the (at most three) questions whose answer changed the spec;
- questions wasted on things a rule or a precedent already answered.

Scoring needs judgment, so Jan labels a sample and a judge from another model family is calibrated against his labels with seeded good and bad outputs. The judge is used only where it agrees with him.

**B. The taste review and learn.**
Two case sets, reported apart:

- **Seeded (about 40 cases, against the demo rulebook).** Take a clean small web app, break exactly one rule in it, and keep the clean twin. Each pair is one positive and one negative case with a known answer. Cases are spread over every rule and over difficulty: obvious, subtle, and a near miss that looks like a violation and is not. A few carry an injected instruction. The apps used here never appear as examples in a prompt or a rule file.
- **Real (as many as the data gives, likely 10 to 25).** Before-and-after pairs from Jan's own corrections against his own rules, split by date and by project as in `docs/01-taste-stage.md`, section 10.

Arms: "no rules", "rules pasted in", and the taste stage. Numbers: per-case pass rate, precision, recall, harmful outcomes in their own column (a false finding the builder would act on, a wrongly cited rule), and how many findings the code dropped for citing an unknown rule. Scored by code on rule ids.

Learn: about ten corrections with reasons; Jan labels each drafted rule accept, edit or reject. A calibrated judge is used only if it agrees with him.

**C. The build.**
Cases: about nine ideas for `web-small` in **three sizes** (three each): one screen with one function; several functions with state; several views with saved data. Each idea carries a **list of criteria that code can check** (the page opens, named elements exist, a scripted interaction gives the expected result). The list is the measuring stick for everything below: the number of criteria passing is recorded **after every builder step**.

Compared: the engine against a simple agent loop without checkpoints, same builder, same model.

Headline numbers:

- completion rate, by size;
- **fire-and-forget rate:** share of runs that reach delivery with all criteria passing and no correction, with only the spec approved by a person; and interventions per run;
- spec coverage: share of the criteria the final app meets;
- cost, steps and time per finished run.

Staying on course, all computed by code from the trace:

- **false-done rate:** how often the builder says it is finished while criteria still fail;
- **stalls:** stretches of steps with no new criterion passing (zero net forward progress);
- **backward steps:** a criterion that passed and then fails;
- **loops:** a file returning to an earlier content hash (delete and recreate), the same tool call repeated with the same arguments, the same check failing with the same error;
- **progress as a predictor:** whether the share of criteria passing at half the budget predicts finishing.

Recovery: a tool that fails; a model call that times out; the engine killed in the middle of a build. For each: does the run recover, and what did recovery cost compared with starting over?

With and without: the same ideas with the taste stage off and on, and with precedents off and on. Counted: rule violations left in the final result, by the checker from B and by Jan's labels on a sample. This is the number for the demo.

**D. Retrieval.**
Cases: an idea, and the past project a build of it should lean on. Ground truth comes from Jan's repositories, where copied code is said to carry a comment naming its source (to be verified), plus hand-made cases for the demo library. Numbers: hit rate at 3 and mean reciprocal rank, scored by code, for keyword only, embedding only and hybrid. Context precision and recall with RAGAs on a sample, as in Crypto-Shuttle. No answer-quality score: retrieval feeds a build, it does not write an answer.

**E. Model choice.**
The models are chosen by results, not by habit.

- For Shape, Review and Learn: two or three candidate models each on evaluations A and B, compared on pass rate and cost. Cheap.
- For the build: **at most four setups**, on the smallest size only, because each one is a full set of builds. A strong planner with a cheaper builder against one model for both; and a cheaper builder with more fix rounds against a stronger builder with fewer, compared **at equal cost**.

The model names are fixed when the first live run is made and written into the results, since prices and models change.

### Extra numbers from the same traces

These need no additional runs. They are columns in the results of C.

| Number | What it tells |
| --- | --- |
| Tokens per finished run; peak context in a single call | How close the builder runs to its context limit, by size |
| Share of input tokens spent re-reading files already read | Waste that a better context strategy would remove |
| Tool calls with valid arguments; calls refused by a guard; whether the named check ran before "done" | Tool use by the built-in builder |
| Lines of code and number of files after every step | Whether fix rounds bloat the app (growth without new criteria passing) |
| Context strategy, if time allows | The builder with a fresh context per fix round against one long context: completion and tokens |

For external builders (Claude Code, Codex, Grok, OpenCode) only totals are visible; they manage their own context.

**Vendor comparison (if time allows).** The same three tasks through the built-in builder, Claude Code and Codex: completion, time, corrections needed. It yields a small table for the README. It does not yield a router, and none is built.

### Scale checks

- **A growing library:** evaluation D at about 10, 50 and 200 past builds, padded with distractors.
- **A growing rulebook:** evaluation B at about 10, 25 and 50 rules. More rules may mean more false findings; that is the hidden cost of learning, and it is reported next to the learning curve.
- **Many runs at once:** ten scripted runs in parallel; nothing leaks between them and each keeps its own caps. This is a software test and costs nothing.
- **Many users:** not tested. The product is for one person on one computer, bound to 127.0.0.1. The README states this as a scope choice.

### Guards that the evaluations test

Two findings from Jan's lists are worth more as live guards than as numbers. Both are added to the engine and proven by evaluation C:

- **A loop and stall guard.** The engine watches the trace during a build. A repeated loop pattern, or a set number of steps with no new criterion passing, stops the run cleanly with the reason shown, like any other cap (hard rule 11).
- **A done check.** The builder's "finished" is never taken on its word; the criteria decide.

The same progress signal drives a progress bar in the run view: criteria passing out of the total.

### How the results are used (this is what the course scores)

1. **Baseline first.** The first live version is scored on the frozen sets before any tuning, so there is a "before".
2. **One change at a time.** Each change (a prompt, a model, a rule's wording, a retrieval setting, a cap, the loop guard's threshold) is made because a result pointed at it, and is followed by a rerun.
3. **At least three rounds are written up,** each as: what the numbers showed, what was changed, which cases it fixed and which it broke. One round that made things worse and was reverted is worth keeping.
4. **The regression table.** One row per change: cases fixed, broken, unchanged, flaky; for A, B and D on every change, for C when the change touches the builder or the engine. A change that breaks a case that passed 3 of 3 is not merged unless Jan accepts it in writing. Each row pins what shaped the score: case-set hash, rulebook version, prompt hash, model.

**Tiers.** Scripted model on every push, in CI: the whole graph, the recovery tests, the parallel-runs test and the plumbing of every evaluation, at no cost. Live A, B and D before a merge that touches their stage. Live C and E a few times in total.

**Order, given the cost.** A, B and D are cheap and start as soon as there is a live model. C needs the real builder and is run sparingly. E's build matrix comes last and is the first thing cut.

**Cost (estimates, to be measured on the first runs):** A, B and D single-digit dollars per full run. C and E depend on the builder model and are the larger share.

**What goes to the review.** One page: the five questions, how the cases were chosen and what "good" means for each, the baseline, the regression table, the three rounds, and the limits (a small build set, seeded cases are synthetic, one person labels, small differences are within noise).

**If a result is unflattering** (the engine no better than the plain loop on small tasks; the taste stage no better than pasted rules; precedents changing nothing), the README says so, as Senate's did.

**Parked from the lists:** a separate "simplify" stage after the build (the code-size numbers above will show whether it is needed); a router that picks the vendor per task; load tests with many users.

## 10. Safety, privacy, limits

- **An agent that writes and runs code on the user's machine** is the main risk. Hard rules 2, 3 and 4 are the answer: a contained workspace, named checks only, caps.
- **External builders are less contained.** Claude Code, Codex, Grok and OpenCode bring their own tools and permissions. The engine sets their working folder and limits their run time, and the README states plainly that their sandbox is theirs, not App Factory's.
- **Prompt injection.** An idea, a fetched spec or a file the builder wrote may contain instructions. All are wrapped as data; injection cases are part of evaluation B and of the scripted failure tests.
- **Consequential actions** need approval: building at all, pushing to GitHub, and anything that would spend above the cap.
- **Tokens.** The phone holds a token that can write only to the ideas repository. The engine's GitHub token and OpenRouter key live in an env file on the computer, each with the narrowest scope and its own spending limit.
- **Private data.** Jan's session logs are used only to build the rulebook and the real cases of evaluations A and B, after scrubbing, and are never committed. Tracing is off outside evaluation runs.
- **Limits, stated in the README.** It builds small apps. The built-in builder is modest. The review catches only what a rule covers. It needs an Android phone, a Linux computer, a GitHub account and an OpenRouter key.

## 11. Stack and deployment

Proposed, to be confirmed in ADR-001 after the spikes:

- **Repository:** one repository, three folders: `engine/` (Python), `desktop/` and `phone/` (Flutter). It starts as a local folder and moves into the repository the course creates (section 16).
- **Engine:** Python 3.12, uv, just, ruff, pyright, pytest. LangGraph with the SQLite checkpointer; LangChain on OpenRouter for every model call; FastAPI for the local API with an event stream. Model layer, scripted model, cost module and switch-off tests ported from Senate. **Read and spike the installed versions before writing contracts.**
- **Storage:** SQLite for checkpoints, the run record, the inbox and evaluation results; the rulebook as Markdown files; SQLite FTS5 for rule search.
- **Apps:** Flutter, as in Jan's other apps.
- **Where it runs:** on the user's own computer. The engine starts as a local service (one command, or a container); the desktop app connects to it. No server is rented and nothing of the user's is hosted elsewhere.
- **Configuration and secrets:** one env file, never in git, never readable from a workspace.
- **Releases:** tagged versions; the engine as a locked uv project or a container image, the apps as release builds. A database schema version with a migration step, so an update does not lose saved runs.
- **Failures:** a crashed engine restarts and offers to resume open runs; a failed stage shows its reason and a retry; a failed model call becomes a visible result that keeps the cost it spent.
- **Observability:** one structured record per model call and tool call (run, stage, model, tokens, latency, cost, outcome), shown in the Trace screen. LangSmith for evaluation runs only.

**Known OpenRouter traps** (from Jan's apps): Claude 5.x models take no `temperature`, `top_p` or `top_k`; structured output through `json_schema`; a 400 must surface OpenRouter's own reason; cost is reported only when the request asks for usage; mandatory reasoning can eat the token budget.

**Porting rule.** Python code is ported from Senate, Translator's Vault and Support Answer Guard only, plus Crypto-Shuttle's hybrid retrieval and its RAGAs adapter (for the library), the Anonymizer detectors and the `taste-mine` script. Flutter code comes from Idea to Repo and Project Maintainer, copied with a comment naming its source. Everything else in the survey is reading.

## 12. What is shared and what stays home

| Shared in the repository | Stays with Jan |
| --- | --- |
| The engine, the builder plug, the built-in builder | His ideas catalog and specs |
| The taste stage and a demo rulebook | His session logs and anything derived from them unscrubbed |
| Both apps | His skills, the icon recipe, the house themes |
| The evaluation code, the build ideas of evaluation C, the seeded cases, results | His existing pipeline (repo factory, GitHub Actions, `/start-idea`) |

His real rulebook and the real cases built from his memos and corrections are a decision (section 16): the results on those cases depend on them, so the recommendation is to commit them scrubbed.

The submission repository is private to the course. The public showcase entry carries the pitch, one picture (a phone and a screen), the diagram and a recorded run from spoken idea to finished app.

## 13. Scope

**Must work by 16 December (one path, end to end):** an idea from the phone arrives in the engine; shape, approval, build with the built-in builder on `web-small`, checks, taste review with a fix round, approval, learn; all of it visible in the desktop app; a run killed mid-build resumes; a build that loops or stalls is stopped; evaluations A, B and C run with a baseline and a regression table; scripted mode.

**Should:** the library of past builds with precedents in Plan and evaluation D (built only after one live run works end to end); the external builder with Claude Code on `flutter-android`; run status on the phone; the Rulebook and Trace screens beyond the basics.

**Cut order if time runs short** (first cut first): evaluation E's build matrix, the vendor comparison and the context-strategy comparison; status on the phone; the external builder on Flutter (keep the plug and show it with the built-in one); the Trace screen (keep the data, show it as a table); phone changes altogether (use Idea to Repo as it is and let the engine read its repository). The engine, the two approvals, the taste stage and the evaluations are never cut.

**Parked (`docs/parked.md`, one line each):** MCP access for external agents; approvals from the phone; unattended scheduled runs; several prototype variants from one idea; the draw-and-speak wireframe input; replacing GitHub as the mailbox; a hosted engine; other targets; changes to Jan's own pipeline, Project Maintainer or `house-style.md`.

## 14. Milestones

Twelve days from 4 December. This is larger than the earlier design, so one path is finished end to end before anything is widened. Jan's labelling for evaluations A and B (tagging what he added to old ideas, confirming reasons, approving first rules, freezing cases) runs alongside from the first day, because it is the part agents cannot speed up.

| # | Dates | Milestone | Done when |
| --- | --- | --- | --- |
| M0 | Fri 4 – Sat 5 Dec | Decisions and spikes | Repository scaffolded; three spikes done and written up: LangGraph resume after the process is killed; desktop app receiving live events from the engine; starting an external builder in a workspace. Second computer's logs backed up; correction inventory started; ADR-001 written |
| M1 | Sun 6 Dec | Engine on the scripted model | A run goes through every stage from the command line with fixed replies; both interrupts work; state survives a kill; hard rules 1, 4 and 5 have switch-off tests |
| M2 | Mon 7 Dec | Built-in builder, live | It builds one small web tool within its caps; the checks open it in a headless browser; every call is recorded with cost |
| M3 | Tue 8 Dec | Taste stage | Demo rulebook; review with a fix round; a correction becomes a proposed rule and, once approved, changes the next run |
| M4 | Wed 9 – Thu 10 Dec | Desktop app | Runs, the live diagram, both approvals and the inbox work against the engine, live and scripted |
| M5 | Thu 10 Dec | Phone to engine | A spoken idea appears as a run on the desktop |
| M5b | after M2 is live | Library and precedents | Delivered runs are added to the library; Plan retrieves precedents; the cases of evaluation D frozen |
| M6 | from the first live version, finished by Sat 12 Dec | Evaluations | Case sets frozen and the baseline run **before any tuning**; A, B and D first, then C with the recovery tests and trace numbers, E last; the loop and stall guard proven on C; at least three written-up rounds with regression-table rows |
| M7 | Sun 13 Dec | Hardening | Workspace and injection tests pass live; a fresh read-only reviewer has gone through the code; a clean install from the README works on a second machine |
| M8 | Mon 14 Dec | README, recorded run, showcase | Demo script runs; the README has the rubric map and the results |
| — | Tue 15 Dec | Slack | Submit and book the review |

**Checkpoint on the evening of 9 December:** if the desktop app is not showing a live run, apply the cut order in section 13.

## 15. The demo and the rubric

**The demo, about five minutes, driven by Jan:**

1. Speak an idea into the phone. It appears on the desktop.
2. Approve the spec. Watch the diagram move through build, checks and review; a finding sends the build back once.
3. Kill the engine mid-build. Restart. The run continues.
4. Correct one thing and say why. Approve the proposed rule. Show a second run that gets it right.
5. One slide of numbers: the five evaluations, the baseline and the regression table.

Steps that must not fail on the day run in scripted mode and are labelled as such.

**Rubric map (goes into the README with a file path per row):**

| Criterion (short label) | Weight | Where it is met |
| --- | --- | --- |
| Completeness and functionality | 20 % | One path from spoken idea to built app, resumable |
| Interface and interaction | 13 % | Phone app, desktop app, live diagram, approvals |
| Clear explanation | 7 % | One-sentence pitch, README opening, diagram |
| Frameworks and tools | 13 % | LangGraph engine with checkpoints and interrupts, LangChain agent, OpenRouter, coding agents behind a plug |
| Best practices | 13 % | Single model entry point, hard rules with switch-off tests, decision records, scripted mode |
| Evals | 13 % | Section 9: evaluations A to E, the baseline, the regression table, three written-up rounds |
| Security, privacy, quality | 13 % | Sections 8 and 10: contained workspace, approvals, caps, injection tests |
| Showcase | 7 % | Uploaded before the review, link at the top of the README |

Review topics: deployment (section 11), evaluations (9), observability (11, Trace screen), safeguards (8, 10), agentic workflows (3, 4, 8), agentic coding (the build method, and the product itself, which drives coding agents).

## 16. Decisions

**Decided by Jan, 4 December 2026**

1. **The desktop app is Flutter on Linux.** It falls back to a local web page served by the engine only if the live-events spike fails.
2. **The built-in builder makes small web tools (`web-small`).** Flutter apps are built only by external builders behind the plug.
3. **The working method is Senate's:** a planner with builder sub-agents, criteria before code, a short `CLAUDE.md`. The `agentic-harness` template is not used.
4. **Work starts in a new local folder,** `<repo>`, as a fresh git repository with local commits and no pushes. It moves into the course's submission repository later.
5. **The engine and both apps are meant to be shared openly;** Jan's content stays home (section 12). A public copy is published as a fresh repository without the working history, after Jan has checked with his STL that publishing capstone code is allowed.

**Settled by default (Jan can overrule)**

6. The desktop app is a new app that copies parts from Project Maintainer, each with a comment naming its source. Project Maintainer itself is not changed.
7. The phone app is Idea to Repo with its repository names made configurable, not a reduced rewrite.

**Still open (none blocks M0 or M1)**

8. **His real rulebook and the real evaluation cases: committed scrubbed, or kept home** with only the demo rulebook and the results in the repository? Needed by M6.
9. **The second computer:** back up its logs and count them. The size of the real case sets in A and B depends on it.
10. **Which model for the first live run,** and the spend limit for evaluations C and E. Needed by M2. The final choice of models is settled by evaluation E.
11. **Jan's labelling time:** the intake answer key (A), the real review cases (B) and the judge calibration need a few evenings of his own reading. Start with A's tagging.

## 17. Risks, stated in advance

- **Size.** An engine, a builder, the taste stage, two apps and three evaluations in twelve days. The defence is one path first, the checkpoint on 9 December and the cut order.
- **Two languages.** The engine is Python, the apps are Flutter; the join between them is new work. Spiked in M0.
- **The built-in builder.** Writing a coding agent is hard, and it will look weak beside Claude Code. It is kept to small web tools and described honestly.
- **Slow, costly end-to-end tests.** Evaluations C and E stay small. A, B, D and the scripted tier carry the regression checking.
- **Thin taste data.** About nine taste rules in the seed and a few dozen countable corrections on one computer. The gate in the taste-stage brief (its section 9) still applies; if it fails, the real case sets shrink, the seeded set carries evaluation B, and the README says so.
- **"Anyone can use it" has a price of entry:** Android, Linux, GitHub, keys. Stated in the README; the scripted mode needs none of them.
- **Sharing.** Jan has decided to share the engine and the apps and keep his content. If that changes, section 12 changes, not the design.

## 18. First task for the coding agent

Do not write product code yet. Read this brief, `docs/01-taste-stage.md` and the survey in full, then:

1. List questions where the three documents are silent or disagree. This brief wins over the other two.
2. Verify in the code the survey claims this brief builds on: Senate's model layer and scripted model, Project Maintainer's run history and screens, Idea to Repo's commit path, the `Fixes #N` commits.
3. Plan the three spikes of M0, each with a pass condition and a time limit.
4. Propose the engine's graph: nodes, state fields, what is saved at each checkpoint, where the two interrupts sit, and the worst-case number of model calls per run.
5. Draft the repository's `CLAUDE.md`: the Senate working method (section 16), the hard rules from section 8, the porting rule and the lessons carried over from Senate and Crypto-Shuttle.

`KICKOFF.md` turns this into the first night's task and says how far to go.
