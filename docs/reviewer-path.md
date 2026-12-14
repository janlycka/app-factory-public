# A path for a reviewer

You have never seen this project. This page takes you from "what is it" to "how do I judge it" in about 10 minutes of running and an hour of reading.

## 1. What it is

App Factory turns a spoken idea into a small built app. An engine takes the idea through fixed stages: it writes a spec, asks you to approve it, builds, checks, reviews against rules you approved, and asks you to approve the result. A Flutter desktop app and a phone app are the two clients; the full picture is in [README.md](../README.md) and the two-page pitch [pitch/app-factory-pitch.pdf](pitch/app-factory-pitch.pdf) (at a glance, architecture; 14 December). The older overview of 4 December is [overview/app-factory-at-a-glance.pdf](overview/app-factory-at-a-glance.pdf).

## 2. See it work in 10 minutes

You need Linux, git, [uv](https://docs.astral.sh/uv/) and, for the full check, Flutter. No key and no model call is used below.

```bash
cd engine
uv sync && uv run playwright install chromium
export PATH=$PWD/.venv/bin:$PATH
FACTORY_MODE=scripted uv run factory run "a todo app" --auto-approve
```

The last line runs one idea end to end on the scripted model and gives both approvals. It ends with `[scripted] run <run id>: status delivered`. The app is in `data/workspaces/<run id>/index.html` (from the repository root) with its own `README.md`. Setting `FACTORY_MODE=scripted` matters if a `.env` file says `live`.

Then look at the run:

```bash
FACTORY_MODE=scripted uv run factory runs              # every run and its status
FACTORY_MODE=scripted uv run factory show <run id>     # the steps, the cost (0), the review round
uv run factory graph                                    # the stages as a picture (Mermaid)
```

The tests, from the repository root (about half an hour; it runs the engine, desktop and phone checks):

```bash
export PATH=$PWD/engine/.venv/bin:$PATH
just check
```

Engine tests only: `just test` (about 20 minutes).

The desktop app (needs Flutter), in two terminals from the repository root: `cd engine && FACTORY_MODE=scripted uv run factory serve`, then `cd desktop && flutter run -d linux`. The rail on the left: **Dashboard** (the production line, To do, Trends), **Production**, **New idea** (type or dictate, then Shape and Send), **Apps** (list, grid or table; an app's page), **Runs** (in the full view only), **To-dos** (one list; requests marked "Request"), **Rulebook** (a table) and **Settings** (search, the setup checklist, Easy or Full view, dark mode). Each window has a glass pane with its search and actions beside a white sheet. The two approvals, **Approve spec** and **Approve result**, open in one click from the Dashboard's To do, the To-dos tab or the bell. A stopped run offers Fix & restart or Delete on its page.

## 3. Where to judge it

- **The brief:** [00-brief.md](00-brief.md) is the one source of intent. Section 13 is the scope, section 9 the evaluations.
- **The hard rules:** [brief section 8](00-brief.md) lists them. Each is enforced in code and has a switch-off test: a plugin in `engine/tests/off_*.py` removes the guard, and the named test must then go red. [`test_switch_off.py`](../engine/tests/test_switch_off.py) runs every pair and asserts red.
- **The evaluations** cover the five questions, the cases, the baselines, what changed and what was left open. [Evaluation summary](evals/summary.md) · [Regression table](evals/regression.md)
- **The decisions** are in `decisions/`: ADR-001 to ADR-033, 34 records (ADR-009 has two). Start with [ADR-001](decisions/ADR-001-stack-and-layout.md).
- **The changes after the brief:** [03-ledger.md](03-ledger.md) lists what was agreed later, and why.
- **The lessons:** [LessonsLearned.md](LessonsLearned.md).
- **The open questions:** the questions file (kept private) holds every assumption made where the brief was silent: what still needs Jan (nothing open on 14 December), the assumptions in force, and the settled ones in its archive.
- **The milestones** list their criteria and test files in `milestones/`: M1 to M64, 70 criteria files (M6 is split into M6a to M6f, M9 has an M9b). [Latest milestone criteria](milestones/M64.criteria.md)

An honest reading of the evaluations: App Factory does not build better than a plain agent loop. It builds with control: two approvals, limits, and a "done" that the criteria decide. The README's comparison table says so with numbers.

## 4. What is not done, and why

- **L14, ready-made downloads** ([ledger](03-ledger.md)): waits for a public copy of the repository. Nothing in it can be built before then.
- **Live checks still open:** [spikes/M18-live.md](spikes/M18-live.md) says which passed and which have not run yet (11 December: L3 and L4 passed on a second try, after two engine bugs they found were fixed).
- **The frontier builder** (Claude Code as an outside builder) passed a live smoke on 7 December ([regression.md](evals/regression.md)); its full evaluation set has not run.
- **Parked ideas** are one line each in [parked.md](parked.md). They are outside the scope.
