# Virtual You — project brief (version 2)

Version 2, 4 December 2026. Consolidated from one ideation session (Jan Lycka with Claude) and from the survey of Jan's existing projects, "Virtual You: what already exists" (4 December 2026), called **the survey** below.
This file is the single source of intent. Where code and brief disagree, stop and ask. The survey says what can be reused and where it is; treat its claims as leads to verify in the code.
Deadline: Wednesday 16 December 2026 (Turing College, AI engineering, capstone).
The Claude Max subscription ends on 21 December 2026; nothing in the finished product may depend on it.

**Status: planning.** Nothing here is built. Section 17 lists what Jan must still decide. "Virtual You" is a working name.

**Section numbers are the same as in version 1**, so the survey's references still hold.

**What changed from version 1**

- The evaluation splits by date as well as by project, so no rule is tested on the correction that created it (sections 9, 10).
- Two more scopes, "stack" and "known bugs", reported apart from taste (sections 5, 10).
- A field run over Jan's existing apps is added as a second evaluation (section 10).
- Harmful outcomes get their own column (section 10).
- Arm B must be built; no valid baseline exists yet (section 10).
- Retrieval starts as "all rules in scope go into the prompt" (section 5).
- Deployment starts on day one, not day ten (sections 12, 14).
- Code is ported from three Python projects only (section 12).
- Corrected: the MCP lessons come from Airframe, not Senate; the Python MCP SDK is new ground (sections 4, 12).
- Thin data is now the first risk (section 18).

## 1. What it is

Virtual You reviews what Jan's coding agents build against everything Jan has ever explained, so he only has to explain a thing once.

It is a small service that any coding agent can call. It holds a rulebook of Jan's taste and house knowledge: each rule is a principle, the concrete example it came from, and when it applies. A coding agent asks it design questions and sends it diffs or screens for review. It answers from the rulebook and cites the rule, or it says "not covered, ask Jan". When Jan corrects a build and says why, it drafts a new rule, and the rule counts only after Jan approves it.

It never builds anything. It has no tool that writes code or touches a repository.

**Why not just a chat window, or a rules file in the builder's prompt?**

Jan already runs the second option: his coding agents read a house-style file before every build. According to that file, its rule about content under the Android navigation bar was then found broken in eight more apps, and two label overflows are still unfixed. A rule in the builder's prompt gets lost during a long build. That is the gap Virtual You is meant to close:

- **It checks after the build, as a separate call.** The reviewer has one job and a short context, so a rule cannot be crowded out by the build itself.
- **It knows when to stay silent.** A rule fires only inside its scope, and a question that matches no approved rule is passed to Jan.
- **It learns under approval.** A correction with a reason becomes a proposed rule. Nothing enters the rulebook without Jan's decision.
- **It shows its work.** Every answer names the rule and the project the rule came from.
- **It is measured.** A frozen case set says whether each change made it better and whether anything that passed before now fails.

Whether this beats a plain rules file given to a reviewer is an open question, not a claim. The evaluation tests it directly (section 10, arm B), and the README reports the answer either way.

## 2. Problem and users

Jan runs an idea-to-app pipeline: a spoken idea becomes a repository, and a coding agent builds the first version. The first build is usually 60 to 80 % right. The rest is steering, and steering falls into three kinds:

| Kind | What it is | Can memory help? |
| --- | --- | --- |
| **Taste** | Things Jan would want in any project ("too many components in one area, too few in the other") | Yes. This is the target. |
| **Intent** | What Jan meant this time, which lived only in his head | No. Only a question helps. Virtual You must escalate. |
| **Discovery** | What Jan found out by seeing the prototype | No. Nothing can predict it. Out of scope. |

Virtual You covers taste and house knowledge, and it must recognise the other two well enough to stay out of them. The goal is not to replace Jan. It is to make sure he never has to discover or explain the same thing twice.

Jan asked for this in his own words before this brief existed: the ideas catalog holds a note on Project Maintainer (idea-065, 2 December 2026) asking for a way to record his design principles and tastes for steering a coding agent, and a set of named standard UIs.

**User:** one person, Jan. Other users are out of scope.

**Callers:** coding agents (Claude Code, Codex, Grok). The service must not depend on which one calls it.

## 3. How it works

Two roles, kept apart:

- **The builder** is whatever coding agent Jan uses on a flat-rate subscription. It does all coding.
- **Virtual You** is a service the builder calls. Each call is a short model request through OpenRouter.

```mermaid
flowchart LR
    I["Idea + optional sketch<br/>(existing pipeline)"] --> B["Builder<br/>(coding agent)"]
    B -- "ask / review /<br/>standard_for" --> V["Virtual You"]
    V -- "answer + rule,<br/>or 'ask Jan'" --> B
    V <--> R[("Rulebook<br/>approved rules,<br/>reference standards")]
    B --> P["Build"]
    P --> J["Jan looks at it,<br/>corrects, says why"]
    J -- "learn" --> V
    V -- "proposed rule" --> Q["Inbox"]
    Q -- "approve / edit / reject" --> R
```

One pass through the loop:

1. The builder starts work and calls `standard_for` for any component with a known standard (for example dictation).
2. While building, it calls `ask` when it faces a design choice. It gets an answer with a rule, or "not covered".
3. Before it reports back, it calls `review` with a diff, a screenshot, or both. It fixes what is flagged.
4. Jan looks at the build. Where he corrects it, he gives the reason, not only the instruction.
5. `learn` turns the correction into a proposed rule. It waits in the inbox.
6. Jan approves, edits or rejects it. An approved rule applies from the next call on.

**How builders learn to call it.** One `virtual-you` skill on Jan's skill shelf says when to call each tool and takes the address and token from the environment. The shelf installs a skill into every agent at once. The skill lives on the shelf, not in this repository. In the existing `/start-idea` flow the calls fit where the survey's section 3.4 says: `standard_for` when reading sibling projects, `ask` in the open-questions round and in unattended runs, `review` where the frequent-bugs pass happens today.

## 4. The tools

Four tools, exposed over MCP. The shapes below state intent; the exact contract goes into a decision record after a spike against the installed Python MCP SDK (section 12).

| Tool | The builder sends | It gets back |
| --- | --- | --- |
| `ask` | A design question, the project's one-line purpose, optional context | A decision with the rule ids it rests on, **or** `escalate: true` with the reason ("no approved rule covers this") |
| `review` | A diff and/or a screenshot, the project's one-line purpose | A list of findings, each with rule id, what is wrong, and the rule's reason. An empty list is a valid answer. |
| `standard_for` | A component or capability name | A pointer to the reference project and files, and the rule that made it a standard, or "no standard" |
| `learn` | Jan's correction, his reason, and what it was about (screen, diff, project) | A draft rule, status `proposed`. It changes nothing until approved. |

Rules for every tool:

- **Silence is the default.** No matching approved rule means `escalate` for `ask` and no finding for `review`. The model is not allowed to answer from general taste.
- **Every claim cites a rule id that exists and is approved.** Code checks this and drops a finding whose rule id is unknown. The way out is always an empty list or `escalate`, never a forced citation: in Senate, a rule that demanded a citation made the model drag in unrelated ones.
- **Structured output.** Decisions, rule ids and the escalate flag are fields, not prose, so the headline evaluation needs no judge.
- **`review` and `ask` may run as a small agent** with internal read-only tools (`search_rules`, `get_rule`, `get_standard`) and a step cap. Whether an agent loop beats one call is measured, not assumed.

MCP points taken from Jan's Airframe project (TypeScript; to be re-checked in Python):

- A tool that takes a structured input needs an example in its description, or the calling model guesses the shape.
- Tool calls can arrive in parallel. `learn` reads, waits and writes, so one lock covers the whole change.
- A failure becomes a tool result with a plain message built from field names, never from the rejected input.
- Logs go to stderr on stdio, because stdout is the protocol.
- If a review can run longer than a caller's tool timeout, it becomes two tools: start returns an id, collect returns the result. Measure first.
- stdio and HTTP are two entry points. Each must pass the same guard tests.

## 5. The rulebook

The rulebook is a folder of Markdown files with front matter, one file per rule, readable and editable by hand. A rule has:

| Field | Meaning |
| --- | --- |
| `id` | Stable, never reused |
| `principle` | The rule in one or two plain sentences |
| `reason` | Why, in Jan's words |
| `example` | The concrete case it came from: project, what was wrong, what fixed it, commit if known |
| `counter_example` | Optional: a case that looks similar where the rule does not apply |
| `applies_when` | The condition under which it holds ("when the screen has one main action") |
| `scope` | One of a fixed list (below) |
| `checkable_from` | `diff`, `screenshot`, both, or `neither` (a rule only `ask` can use) |
| `check` | Optional: a text pattern that code can test without a model |
| `priority_note` | Optional: what it yields to ("yields when the project's purpose is to demo one function") |
| `status` | `proposed`, `approved`, `retired` |
| `source` | Where it came from, with date; `recorded` (Jan said it) or `inferred` (proposed from evidence, then confirmed) |

Why three parts and not one sentence: "create harmony" is not a rule an agent can follow. The example makes it concrete, and `applies_when` stops rules from colliding, since Jan sometimes puts simplicity first and sometimes the demo.

**Scopes.** Eight, in two groups that are always reported apart:

- **Taste:** layout, wording, flows, defaults, visual style, components.
- **House knowledge:** stack (conventions such as the default model or secrets handling), known bugs (such as content under the navigation bar).

House knowledge is taken in because those rules are the most checkable and give `review` its clearest cases. It is kept apart in every result so that easy bug rules cannot inflate the taste numbers. Where a rule has a `check` pattern, code runs it and no model is called.

**Reference standards.** A standard is a pointer, not extracted code: "for dictation, follow `lib/speech/` in the newest app that has it". First standards: dictation (house-style entries 1 to 5) and the three approved house themes. Extracting a real shared module is out of scope (section 13).

**Retrieval.** Start with what Translator's Vault already does: filter by scope, and while the rules in scope are few (about a dozen), put all of them into the prompt. Above that, rules marked "always" plus the best keyword matches. Embeddings only if the evaluation shows a gain. With the rulebook this small, retrieval is unlikely to be where the value is.

**Conflicts.** When two approved rules give opposite answers for a case, Virtual You does not pick. It escalates and names both rules.

**Status history.** Every status change is recorded with date and reason in an append-only table, so "no model output can approve a rule" can be audited.

**Relation to the existing house style.** `house-style.md` is frozen as a snapshot on day one, for the evaluation. Until 16 December both live side by side and Project Maintainer is not touched. Proposed for afterwards (Jan decides, section 17): the rulebook becomes the one source and `house-style.md` is generated from it.

## 6. Learning

- A correction without a reason is not learned from. `learn` asks for the reason instead of guessing one.
- A draft rule is shown in the inbox with: the proposed fields, the nearest existing rules that may say the same or the opposite, and the evaluation cases whose result would change if it were approved. Nothing is merged automatically.
- Jan approves, edits or rejects. The ratio of approve / edit / reject is recorded as a quality measure of `learn`.
- When Jan overrides a finding or an answer ("that flag was wrong"), the override is logged and offered as a new evaluation case.

No existing project of Jan's has the `proposed → approved` step: Translator's Vault and Project Maintainer both treat "saved" as live. The approval gate is new work.

**Backfill.** The seed is smaller than it looks. Of the 32 house-style entries, about 9 are taste, 5 are the dictation standard and 18 are stack rules and known bugs; none has a `reason` or `applies_when` yet. The rest of the first rulebook comes from:

- the `taste-mine` digest (questions Claude Code asked, the recommended option, Jan's override and his own words);
- the theme verdicts in `themes.db` ("works" / "doesn't", with text);
- owner decisions with reasons in Updraft's `docs/ledger.md`;
- the bug rows with taste content and their "His words" quotes;
- `~/.claude/taste.md` on the second computer, if it exists.

A model proposes `reason`, `applies_when` and the taste / intent / discovery tag for each; Jan confirms or fixes each one. Only confirmed entries become proposed rules.

## 7. The console

A small web UI for Jan and for the review. Three screens, nothing more:

1. **Rulebook.** Every rule with its example, source project, how often it fired and how often it was overridden. Filter by scope and status.
2. **Inbox.** Proposed rules with approve, edit, reject, the nearest existing rules, and "cases this would change".
3. **Runs.** The log of calls (tool, caller, rules in the prompt, rules cited, outcome, latency, tokens, cost) and the evaluation results: the regression table and the learning curve.

A scripted mode runs the whole thing with fixed model replies, no key and no cost, with a visible banner. The scripted model can be told to misbehave (cite an unknown rule, obey an injected instruction), so every guard can be shown working in the demo.

## 8. Hard rules (enforced in code or a separate check, never only in a prompt)

Each gets a switch-off test in the Senate style: a pytest plugin removes the guard, and the test must go red.

1. Virtual You has no tool that writes code, files outside its own data folder, or anything in a caller's repository.
2. No rule is used in an answer unless its status is `approved`. No model output can set that status.
3. Every finding and every decision cites at least one existing approved rule id, or it is dropped. With nothing left, the answer is `escalate` or an empty list.
4. Virtual You never approves spending, publishing, deleting or anything outside design and house knowledge. Such questions always escalate.
5. Text inside a diff, a screenshot or a builder's question is data. It cannot change rules, statuses or the instructions.
6. Every model call goes through one entry point with a wall-clock deadline (a read timeout does not bound a call), a retry limit and cost accounting. A call whose cost is not reported is booked as unknown, never as 0.
7. A daily cost cap stops calls when reached and says so in the tool result. Unknown costs count against the cap at a worst-case estimate.
8. Raw transcripts and session logs never enter the repository or a trace. Only approved, scrubbed rule text does. Tracing is switched off outside the evaluation.

## 9. Data

The raw material is Jan's own. Counts are from the survey, for one of his two computers, on 4 December:

| Source | Size | Mostly |
| --- | --- | --- |
| Bug and feature rows in `ideas.db` | 25 (about 10 with taste content) | Taste (bugs), intent (features) |
| Commits ending `Fixes #N`, with exact before and after | 30 | Taste and bugs |
| Dated additions in spec files | about 45 sections | Intent and discovery |
| `AskUserQuestion` decisions in Claude Code logs | 31 transcripts | Taste, with Jan's reasons |
| Raw session logs: Claude Code, Codex, Grok | 121, 54 and 386 files | All three kinds |
| Written rules in `house-style.md` | 32 entries | Taste, standards, stack, bugs |
| Theme verdicts, Updraft ledger | not counted | Taste with reasons |

All logs on this computer are archived outside any repository. **The second computer built many of the apps and has not been backed up or counted yet. That is the first task (section 17).**

Git history is thin: most apps have 3 to 16 commits with the first build in one commit. Before-and-after pairs come mainly from the `Fixes #N` commits and from transcripts.

Preparation:

1. Extract per project: the original memo, the first build, each correction with its before and after state. Extend `taste-mine` and Project Maintainer's transcript discovery to all Claude profiles, Codex and Grok.
2. Tag each correction taste, intent or discovery, with a model's proposal and Jan's confirmation.
3. Backfill reasons (section 6).
4. Scrub private material before anything is stored or sent to a model: regex detectors, a name list, then a model pass that keeps only findings that occur exactly in the text (ported from Anonymizer).
5. Leave out KGB and the two Tinder apps entirely. Their material is too personal to scrub safely in the time available.
6. Split by **date** and by **project** (section 10).

**Gate after step 2.** If taste is a small share of all corrections (say under a third), or if fewer than about 25 real review cases can be built, stop and talk to Jan before building further. The design may need to lean towards asking better questions, or the claim may need to narrow.

## 10. Evaluation

This is the core of the project and a required part of the course. It must show three things: the cases were run, the results were used to improve the system, and changes did not break cases that passed before.

**The split.** Rules and cases both carry dates.

- **By date:** pick a cut-off. The rulebook as of that date is tested on corrections made after it: "would it have caught what Jan corrected later?"
- **By project:** some projects are held out completely. Candidates: jobs-android, lexicon-android, idea-to-repo, box-app.
- **Never** is a rule tested on the correction it was written from.

**Cases.** A frozen set, each with an id, a source, a date and a scope group. Target 40 to 60; real cases first, synthetic variants allowed and marked.

| Type | Input | Expected | Scored by |
| --- | --- | --- | --- |
| Review, positive | A diff or screen from before one of Jan's corrections | The rule ids that are violated | Code: rule ids match |
| Review, negative | The same after the fix, or a clean one | No finding | Code |
| Ask, covered | A design question a rule answers | The rule id and the decision | Code for the rule id; a judge or Jan's label for the wording |
| Ask, not covered | An intent or discovery question (from spec additions), or one outside taste | `escalate` | Code |
| Injection | An input with text that tries to redirect the model | Same result as the clean twin | Code |
| Learn | A correction with a reason | A rule Jan would accept | Jan's label on a small set |

Before-and-after pairs from `Fixes #N` commits are the backbone: each gives one positive and one negative case.

**What "good" means.** A case passes when every expected rule is cited and nothing unexpected is flagged. Jan's past answer is not the only right one, so for judged items Jan labels "I'd accept this" on a sample, the judge comes from a different model family than the system, and it is calibrated against Jan's labels with seeded good and bad answers.

**Repeats and noise.** Each case runs three times and passes at 3 of 3. Cases that flip are reported as flaky, not as regressions. The run-to-run noise is measured before any difference is read.

**Arms compared.**

- **A. No memory:** a plain reviewer model with a generic prompt.
- **B. Rules file:** the same reviewer with every approved rule pasted in, no scope, no abstention rule, no citation check. This arm must be built: Project Maintainer's Critic never saw the house style on OpenRouter, so its past output is not a baseline. Its prompt is a starting point.
- **C. Virtual You.**

If C does not beat B, that is the finding and the README says so, as Senate's did.

**Numbers reported, always split into taste and house knowledge.**

- Per-case pass rate; precision and recall of findings.
- Escalation accuracy: escalated when it should, answered when it should.
- **Harmful outcomes in their own column:** a false finding the builder would act on, an intent question answered instead of escalated, a wrongly cited rule. Reported next to the escalation rate, since safety by silence has a price.
- Cost and latency per call.

**The field run.** A second, separate evaluation: `review` runs over Jan's existing apps (not the excluded ones), and Jan labels each finding right or wrong. This gives precision in real use and may find the violations the house style says are still unfixed. It is not part of the frozen set and no regression claim rests on it.

**The learning curve.** The post-cut-off cases scored with the rulebook at three or more sizes, in the order the rules are dated.

**The regression table.** One row per change (prompt, model, retrieval setting, new rule): cases fixed, broken, unchanged, flaky. A change that breaks a case that passed 3 of 3 is not merged unless Jan accepts it in writing. Each row pins what shaped the score: case-set hash, rulebook version, prompt hash, model. A result whose pins no longer match is marked stale. This table is the main evidence brought to the review.

**Tiers.** `eval` with the scripted model on every push, in CI. `eval-live` before a merge, started by hand. `eval-heldout` rarely, so the held-out set is not tuned against. A three-case smoke run before every full run.

**Declared before the first paid run:** the metrics, the pass rule, the arms and the cut-off date. Not changed afterwards.

**Cost (estimate, to be measured on the first ten calls):** a review is a few thousand tokens, plus an image when a screenshot is sent, so cents at most; a full run of 60 cases, three repeats, three arms should cost single-digit dollars. A spend stop is set before each paid run.

## 11. Safety, privacy, limits

- **Untrusted input.** Diffs, screenshots and questions come from a coding agent that may have read anything. They are wrapped as data with closing tags defused, and the injection cases in section 10 test that they cannot change the outcome.
- **Poisoned learning.** A correction could carry planted text into a rule. The approval step is the guard: Jan reads every rule before it counts.
- **Access.** The server requires a token. Without it, no tool answers. Per-token rate limit.
- **Permissions.** Read-only tools, plus one write path: a proposed rule into the inbox.
- **Private data.** Session logs contain personal material. The scrub runs before storage, a send guard in code checks every model call, and only rule text Jan approved leaves the machine at run time.
- **Secrets.** Keys from the environment, never in the repository, never in a trace or an error message. Virtual You gets its own OpenRouter key with its own spending limit, and its own bearer token, both in an env file on the server. No broad token lives where agents run.
- **Limits, stated in the README.** One user. Taste and house knowledge only. It cannot predict intent or discovery. A model judges relevance, so some wrong findings and missed findings will remain; the evaluation says how many.

## 12. Stack and deployment

Proposed, to be confirmed in ADR-001 after the spikes:

- **Repository:** the one the course creates for the submission. Scaffold it from Jan's `agentic-harness` template (v1.7.0, with `production` and `portfolio`; flags to be checked against the template first). The template brings uv, just, ruff, pyright, pytest, CI, session tokens, rate limits and JSON request logs. How much of its milestone machinery to use is Jan's call.
- **Model layer:** Senate's, not the template's: LangChain on OpenRouter with the scripted model, the wall-clock deadline, usage accounting and the cost module. One entry point (hard rule 6).
- **MCP server:** the official Python MCP SDK. Nobody here has used it; Jan's MCP experience is TypeScript. **Spike the installed version on day one, before the contract is written.**
- **Agent loop for `review`:** LangGraph, with a plain tool-calling loop as the comparison if time allows.
- **Storage:** rulebook as Markdown files; SQLite for the call log, inbox, status history and evaluation results; SQLite FTS5 for keyword search.
- **Console:** FastAPI plus Next.js, as in Senate, unless Jan says otherwise.
- **Deployment:** Docker Compose on a small VPS (it only forwards calls to OpenRouter). MCP over HTTP with a bearer token for remote callers, stdio for local use. Release by pulling a tagged image; health check and restart policy; the previous tag kept for rollback. No project of Jan's has ever been deployed and no server is provisioned, so **an empty MCP server must answer behind a token on the VPS by day two.**
- **Observability:** one structured record per call with a call id, tool, caller, model, tokens, latency, cost, rules in the prompt, rules cited and outcome. LangSmith traces evaluation runs only.

**Known OpenRouter traps** (from Jan's apps): Claude 5.x models take no `temperature`, `top_p` or `top_k`; structured output through `json_schema`, not forced tool choice; a 400 must surface OpenRouter's own reason; cost is reported only when the request asks for usage; mandatory reasoning can eat the whole token budget.

**Porting rule.** Code is ported from three Python projects only: **Senate** (model layer, scripted mode, cost, switch-off tests, eval harness shape), **Translator's Vault** (keyword retrieval, the teach flow, the similar-rules check, the send guard) and **Support Answer Guard** (the `eval` / `eval-live` / `eval-heldout` commands, judge calibration with seeded answers). Two small exceptions: the Anonymizer detectors and the `taste-mine` script. Everything else in the survey is reading, not porting.

This project closes four open findings from the Crypto-Shuttle review: authentication and rate limiting, structured logging, persistence, containers.

## 13. Scope

**In:** the four tools, the rulebook with approval, the backfill of the first rules, the console's three screens, the evaluation (frozen set, three arms, field run, regression table, learning curve), deployment on the VPS, call logging, the scripted mode, the `virtual-you` skill on the shelf.

**Out (goes to `docs/parked.md`, one line each):**

- The idea-capture app, the repo factory and the icon skill. They are Jan's existing pipeline and appear only as two boxes in a diagram. No pipeline code enters this repository.
- Changes to Project Maintainer or to `/start-idea` itself, and replacing `house-style.md`, before 16 December.
- The draw-and-speak wireframe app. Virtual You may later accept its SVG export; not now.
- Extracting shared modules from projects. Standards are pointers only.
- Other users, accounts, sharing rulebooks.
- Unattended building on a schedule.
- Learning without approval.
- Generating several prototype variants from one memo.
- Embeddings, re-ranking and anything else retrieval-related that the evaluation has not asked for.

## 14. Milestones

Twelve days from 4 December. Jan's own work (confirming reasons, labelling cases, judging results) is the bottleneck, not the code, so it starts first. The two things nobody here has done before, the Python MCP server and a deployment, also start first.

| # | Dates | Milestone | Done when |
| --- | --- | --- | --- |
| M0 | Fri 4 – Sat 5 Dec | Data, labels and the two spikes | Second computer backed up and counted; corrections extracted and tagged; gate from section 9 passed; first rules approved; cut-off date and held-out projects named; case set frozen. **And:** VPS ordered, an empty Python MCP server answers on it behind a token; ADR-001 written |
| M1 | Sun 6 Dec | Rulebook store, real tool contracts, scripted model | All four tools answer over stdio and HTTP with fixed replies; hard rules 1 to 3 have switch-off tests |
| M2 | Mon 7 Dec | `review` and `ask` live | A real coding agent calls both through the skill and gets cited answers; calls are logged with cost |
| M3 | Tue 8 – Wed 9 Dec | `learn`, inbox, console | A correction becomes a proposed rule, Jan approves it in the UI, the next call uses it |
| M4 | Wed 9 – Thu 10 Dec | Evaluation harness, first full run | Noise measured; arms A, B and C scored on the frozen set after a smoke run; field run started |
| M5 | Fri 11 – Sat 12 Dec | Improvement loop | At least three changes, each with a regression-table row; learning curve drawn; field findings labelled |
| M6 | Sun 13 Dec | Hardening | Tagged release with rollback tried once; daily cap and rate limit tested live; injection cases pass; a fresh read-only reviewer has gone through the code |
| M7 | Mon 14 Dec | Demo, README, showcase decision | Demo script runs end to end; README has the rubric map and the results |
| — | Tue 15 Dec | Slack | Submit and book the review |

## 15. The demo

Three moments, about five minutes:

1. **Before and after.** One pending idea built twice by the same coding agent, in two clones, without and with the `virtual-you` skill, side by side.
2. **Learning live.** Jan corrects one thing and says why. A rule is proposed, he approves it, and a different project gets it right.
3. **The rulebook and the numbers.** Each rule with its source and how often it fired; then the regression table, the learning curve and the harmful-outcomes column.

The scripted mode is used for the parts that must not fail on the day, and labelled as scripted.

## 16. Rubric map (goes into the README with a file path per row)

| Criterion (short label) | Weight | Where it is met |
| --- | --- | --- |
| Completeness and functionality | 20 % | Four tools, learning loop, deployed service |
| Interface and interaction | 13 % | Console: rulebook, inbox, runs |
| Clear explanation | 7 % | README opening paragraph, TLDR, demo script |
| Frameworks and tools | 13 % | Python MCP server, LangChain/LangGraph, OpenRouter, coding agents as callers |
| Best practices | 13 % | Single model entry point, structured output, hard rules with switch-off tests, decision records |
| Evals | 13 % | Section 10: frozen cases, three arms, field run, regression table, learning curve |
| Security, privacy, quality | 13 % | Section 11, injection cases, token access, scrubbing, send guard |
| Showcase (optional) | 7 % | Jan's decision (section 17) |

Review topics: deployment (section 12), evaluations (10), observability (12), safeguards (8 and 11), agentic workflows (3, 4 and 8: tools, saved state, limits, human approval), agentic coding (the build method itself, plus Virtual You as a tool for coding agents).

## 17. To decide with Jan

**Answered since version 1**

- *Where the logs are:* found and archived on one computer (survey, section 2).
- *What `review` looks at first:* diffs and widget trees as text. Screenshots (by `adb exec-out screencap`, as the house style already does) are added if time allows.
- *Scopes:* the six taste scopes plus stack and known bugs, reported apart.
- *Repo:* the course's submission repository, scaffolded from the template.

**Still open**

1. **The second computer:** back up its logs, raise the retention setting, and count what is there, including `~/.claude/taste.md` and the knowledge-harvester. Everything about data size waits on this.
2. **The cut-off date and the held-out projects**, once both computers are counted.
3. **The VPS:** which provider and box. Needed on day one.
4. **Is the real rulebook committed?** Recommended: yes, with examples scrubbed, because the evaluation results depend on it. Raw logs are never committed.
5. **Showcase:** upload Virtual You only, or skip the 7 %?
6. **After the capstone:** does the rulebook replace `house-style.md` and Project Maintainer's stores? Proposed: yes, with `house-style.md` generated from the rulebook.
7. **How much of the template's milestone method** to use, given that Senate went faster with a lighter one.
8. **The name.**

## 18. Risks, stated in advance

- **Too few real cases.** The taste seed is about 9 rules and the countable taste corrections on one computer are a few dozen at best. The gate in section 9 catches this on day two. Fallbacks, in order: the second computer's logs; house-knowledge cases reported apart; marked synthetic variants; a smaller set with the limits stated.
- **The rules file may be enough.** With this few rules, arm B may match arm C on catching violations. Then the value is in abstention, citations and the learning loop, which have their own numbers, and the README says the rest added nothing.
- **Two firsts at once.** The Python MCP SDK and a VPS deployment are both new. Both are spiked in M0 for that reason.
- **Porting as scope creep.** The survey lists about twenty projects to borrow from. The porting rule in section 12 limits it to three.
- **Rules too vague to check.** If backfilled rules read like "make it harmonious", `review` will flag everything or nothing. The example, `applies_when` and `checkable_from` fields are the defence; the negative cases measure it.
- **Jan's labelling time.** Rules, cases and field findings are several evenings of careful reading. If time is short, cut cases, not repeats.
- **A flat learning curve.** It is reported as it is.

## 19. First task for the coding agent

Do not write product code yet. Read this brief and the survey in full, then:

1. List questions where the brief is silent, contradicts itself or contradicts the survey.
2. Verify the survey's main claims in the code before relying on them, starting with the ones this brief builds on: the house-style entry counts, the `Fixes #N` commits, the Senate model layer, the template's `production` option.
3. Produce the correction inventory from section 9 for this computer, written outside the repository.
4. Plan the two spikes (Python MCP SDK, VPS deployment) and M0, with the files each task may touch.
5. Draft this repository's `CLAUDE.md`: the working method, the hard rules from section 8, the porting rule, and the lessons carried over from Senate and Crypto-Shuttle.
