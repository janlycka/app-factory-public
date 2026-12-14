# App Factory — change ledger

Started 5 December 2026, extended 6 December (L11 to L16). Changes agreed in conversation (Jan with Claude) **after** the brief's last amendment on 4 December (evaluations A to E, hard rule 11, the library). The brief (`docs/00-brief.md`) is not edited; this ledger sits beside it as `docs/03-ledger.md` and wins where the two differ.

Each entry: what changes, why, the smallest version worth building, and how to tell it is done. Nothing here outranks the open must-haves in the brief.

## Order of work

1. Criteria per spec, done check, loop and stall guard (ADR-009, already in the brief).
2. Case sets frozen and the first baseline (brief section 9). **Evals are still at zero.**
3. L1 Apps with a life, with L2 and L3, which depend on it.
4. L4 Wireframe before the build.
5. The library (brief, M5b), then L5.
6. L6 to L10 as time allows.

## Entries

### L1. Apps, not runs

**Status (12 December):** Built in M7.

- **Change:** the desktop's main list is apps. An app has a life: idea, built, then fixes and features. A run is one step in that life.
- **Why:** the user wants the app; a list of runs is the machine's view. It is also what separates a factory from a one-shot generator.
- **Needs:** a **follow-up run** on an existing app: same workspace, a new short spec (the fix or feature), the same stages, both approvals.
- **Done when:** a delivered app can take a feature request, and the app's page shows its history of runs.

### L2. Type an idea on the desktop

**Status (12 December):** Built in M7.

- **Change:** a plain input on the desktop to add an idea, or a fix or feature for an existing app, without the phone.
- **Smallest version:** a text field, not a chatbot. A new idea starts a run; text entered on an app's page starts a follow-up run (L1).
- **Done when:** both paths work and the entry is recorded like one from the phone.

### L3. Features dictated on the phone, picked up while building

**Status (12 December):** Built in M7.

- **Jan's wish:** say "wouldn't it be cool if this app also did X" into the phone; it goes to GitHub as a feature; the engine's sync notices and takes it on board, even while the app is being built.
- **Reuse:** Idea to Repo already reports bugs and features, and the engine already polls the ideas repository (ADR-007). Extend the poll to features for known apps.
- **Recommended reading:** a feature that arrives during a build is **queued as a follow-up run** (L1) that starts when the current run ends. It is not injected into the running build: that would change an approved spec behind the user's back (hard rule 1) and make runs impossible to compare.
- **Shown:** the app's page says "1 feature waiting".
- **Done when:** a feature spoken on the phone appears on the app within one poll and becomes a follow-up run after approval. With autopilot (L6) it may start by itself.

### L4. Wireframe before the build

**Status (12 December):** Built in M8.

- **Change:** at the first approval the user sees the spec **and** a rough wireframe, and approves both.
- **Why:** much of Jan's steering is discovery: he knows what he wants once he sees something. A wireframe is the cheapest thing to see, so the reaction moves in front of the build.
- **How:**
  - Shape proposes two or three layouts (for example: table, cards, minimal). The user picks one.
  - A short text instruction can adjust the picked one. No dragging.
  - The model outputs boxes and labels as data; **code draws the SVG**, so it stays tidy and comparable.
  - The builder gets the wireframe with the spec. The review checks the built screen against it.
- **What is saved:** the approved wireframe goes into the library with its idea, so a similar idea later starts from it. It is **not** a rule: a wireframe is what was meant this time. A rule still needs a stated reason, through learn.
- **Evals:** how often the user's pick was the layout ranked first; corrections at the result approval with and without the wireframe step; share of builds that match the approved wireframe.
- **Done when:** a run stops at the first approval with layouts to choose from, and the delivered screen is checked against the chosen one.

### L5. Show what was reused

**Status (12 December):** Built in M9 (the library and precedents; the floor in M9b).

- **Change:** the result approval and the app's page list the precedents the build leaned on ("built on the dictation screen from app X").
- **Why:** it gives retrieval a face and explains speed. Depends on the library.
- **Not claimed:** a time saving, unless the with-and-without comparison in evaluation C shows one.

### L6. Autopilot, earned

**Status (12 December):** Built in M14: the trust number is shown; the switch that skips approvals stays parked, as agreed.

- **Change:** a trust number per kind of app, from two signals: how often the factory's first-ranked layout was the one picked (L4), and how often a result was accepted without correction.
- **For the capstone:** build and show the number. The switch that skips approvals stays parked.
- **Rules for the later switch:** offered only when the number is high for that kind of app; it still stops on a spec that conflicts with a rule, a loop or stall, or a cap; it never publishes by itself.

### L7. What the screens show

**Status (12 December):** Built in M14.

- **Principle:** show decisions and exceptions, hide mechanics. The main screens answer: what is waiting for me, what did it assume, why did it stop and what did it cost, what does it know about my taste.
- **Change:** framework names, the fix loop, token counts and the trace move behind a "Details" door on each run. The trace stays; it is needed on a bad day and for the review.

### L8. Rule cards with a history

**Status (12 December):** Built in M14.

- **Change:** each rule is a card showing where it came from (the correction and the app) and what it has done since (applied in N apps, overridden in M).
- **Not built:** arrows between rules. Rules do not link to each other; the history is what is real.

### L9. Builders in three tiers, and OpenCode

**Status (12 December):** Built in M11: OpenCode and Claude Code as outside builders; the README states the three tiers.

- **Change:** the README presents three ways to build:
  1. **Native:** the built-in builder. With a local model, nothing leaves the machine.
  2. **Open source:** OpenCode as an outside builder, on the user's own model setup.
  3. **Frontier:** Claude Code, Codex or Grok on a subscription.
- **Wording to keep accurate:** the native builder still calls a model; only with a local model server is it free of outside services. OpenCode is open source, but its model calls cost money unless local.
- **State (5 December):** no outside-builder adapter exists yet; the README's OpenCode section describes something not built. Build the adapter or mark the section as planned.
- **Not the default:** OpenCode brings its own shell and file tools, so hard rules 2 and 3 do not hold inside it, and the build evaluation sees only its totals.

### L10. A model per stage

**Status (12 December):** Built in M14 (the setting per stage); evaluation E, which was to fill in the table, was cut.

- **Change:** one setting per stage (shape, build, review, learn): "cheap", "balanced" or "best", mapped to whatever model servers the user has. Evaluation E fills in the table with evidence.
- **Parked:** budgeting across several subscriptions ("token maxing") as a scheduler of its own. The first step toward it, later: use the server that has room and fall back when one hits its limit.

## Entries added 6 December

Agreed after the repository review of 6 December. L1 to L5 and evaluations C version 2 and D are built; L6 to L10 were the night's work under [`KICKOFF-2.md`](history/KICKOFF-2.md). The entries below come next.

**Order:** L11, then L12, L16, L13. L15 when Jan's list exists. L14 when a public copy is made.

### L11. Flutter apps (the `flutter-android` target)

**Status (12 December):** Built in M16; one smoke set for Flutter, its full evaluation set not run.

- **Change:** the factory can build and check a Flutter app, through an outside builder (OpenCode, Claude Code). The built-in builder stays on small web tools.
- **Why:** phone apps are what Jan builds every day. Without this target the factory does not replace his current way of working.
- **Checks, run by code:**
  - `flutter analyze` is clean;
  - the tests pass;
  - a debug build succeeds;
  - the app installs and starts on an Android emulator, and a screenshot is taken for the taste review.
- **Who writes the tests.** A builder that writes its own tests grades its own homework. So a separate step turns the approved criteria into tests **before** the build. The builder may add tests but may not change those; the engine checks their hash after every round.
- **Time.** Every check is a build, so minutes, not seconds. This target gets its own caps, and the criteria are probed once per round, not after every step.
- **Guard:** the engine installs only on an emulator. A real phone needs its own approval.
- **Taste:** the demo rulebook gets a few rules that apply to a phone screen. Jan's own Flutter rules stay home.
- **Evaluation:** three Flutter ideas as a new, small set of evaluation C with its own baseline. Completion, false "done", time per run.
- **Not included:** iPhone builds (they need a Mac); store publishing.
- **Done when:** an idea such as a gym tracker goes from spec to an app running on the emulator, with its screenshot reviewed against the rules. Trying it on a real phone is Jan's part.

### L12. The phone app lives in this repository

**Status (12 December):** Built in M17.

- **Change:** a simplified copy of Idea to Repo in `phone/`, depending on none of Jan's other repositories.
- **Keep:** record an idea by voice or text; shape it into a name and a pitch; commit it to an ideas repository; send a fix or feature for an existing app.
- **Remove:** the repo-maker trigger, collaborators, the Dreamer, and any hard-coded repository name, owner, key or theme.
- **Settings on first start:** the ideas repository, a token that can write only to that repository, and the model used for shaping.
- **The commit format stays exactly what the engine's intake reads** (ADR-007), with a test that feeds the phone's output to the intake.
- **Done when:** the build passes analyze and its tests, and Jan has installed it and sent one idea that arrives as a run.

### L13. An easy view and a full view, and a setup checklist

**Status (12 December):** Built in M20.

- **Change:** one interface with two levels. The easy view is the default and shows nothing a newcomer would not understand. One switch reveals the rest. This extends L7; it is not a second interface.
- **Setup checklist:** a first screen with one line and a tick per step: a model answers; the ideas repository can be read; the tokens work; the browser check runs; the phone has sent an idea; an outside builder was found (optional). Each failed step says what to do.
- **Done when:** a clean install shows the checklist, and every tick turns green by following only what the screen says.

### L14. Ready-made downloads

**Status (12 December):** Not built: it needs a public copy of the repository, which only Jan can decide to make.

- **Change:** release builds of the phone app and the desktop app attached to the public repository's releases page, so nobody has to build anything to try it.
- **Rules:** no key is compiled into a build. The setup notes say that the phone app is installed from outside the store, and that anyone wary can build both apps from the code.
- **When:** only with the public copy.

### L15. One interface pass after real use

**Status (12 December):** Built in M18 (Jan's list of 8 December); his later rounds became M22 to M29.

- **Process, not a feature:** Jan builds an app with the factory and notes every moment he hesitates. He hands the agent the whole list at once, and the interface changes once.
- **Direction:** most changes are expected to be removals. Each screen answers one question.

### L16. Every built app carries its own README

**Status (12 December):** Built in M19.

- **Change:** deliver writes a short README into the app's folder from what the run already knows: what the app is, how to start it, what was checked and passed, what was assumed.
- **Why:** the pitch says an app comes out "with its record". This makes that true for someone who only sees the app's folder.
- **Done when:** a delivered app has the file, and a test checks it names every criterion that passed.

## After the capstone

Written down so they are not lost. Not to be built before submission.

- **Lanes.** A lane is a builder plus a limit on how many runs go at once. Several lanes inside the one engine, sharing one rulebook and one library, with one overview screen. Not several separate factories: that would split the taste.
- **More builders in the same plug:** Codex, Grok.
- **Pairing the phone on the local network by QR code,** so ideas reach the computer without GitHub. It changes a safety rule: the engine would listen beyond the computer itself, so it must be an opt-in switch, with the token inside the QR code.

## Raised, not decided

- A rule that is overridden several times comes back to the inbox asking for a narrower "applies when".
- The factory builds one of its own small features, as a demo and a test.
- A status line per idea on the phone ("built, waiting for you", "stopped: looping").

## To check at the next repository review

- The night's work under [`KICKOFF-2.md`](history/KICKOFF-2.md): outside builders live with OpenCode; the taste-review rounds on OpenRouter; the README in the new voice; the MIT licence file.
- Is the one-page analysis there on why the engine finishes fewer builds than the plain loop?
- Which of L6 to L10 were built, and does each meet its "done when"?
- Does the README list only what works today?
