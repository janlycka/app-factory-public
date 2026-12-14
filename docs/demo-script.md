# Demo script: the course review, 16 December 2026

Five minutes, driven by Jan. Six steps. The slide for step 6 is
[demo-numbers.md](demo-numbers.md). Preparation, what scripted mode is, what can go wrong
and the showcase recording are in the appendix at the end.

Steps 2 to 5 run on the scripted model, as brief section 15 asks for "steps that must not
fail on the day". The cloud at the right of the title bar says so the whole time: it is
struck out in amber, and its tooltip reads **Scripted — no model, no cost**. Step 1 is real
on the phone side: real speech, real shaping on the phone, a real commit to the ideas
repository, a real pull by the engine.

The desktop is a side rail (Dashboard, Production, New idea, Apps, Runs, To-dos, Rulebook,
Settings) and a title bar with the cloud, the bell and the page's (i). Ctrl+Tab or PageDown
goes to the next tab, Ctrl+Shift+Tab or PageUp to the one before.

## 1. Speak an idea into the phone (45 s)

- **Click.** Phone: **New Idea** (the wide button with a +, at the bottom right of the ideas list). Hold the
  silver mic: "A water counter: I tap once per glass, and it shows today's total." It turns
  red and the field grows while you talk; let go to stop. Press **Shape** (sparkle), then
  **Send** (paper plane).
- **Appears.** The phone shows "Added idea-..." with **Open**. Within about 15 s the
  desktop's bell gets a count, and the Dashboard's **To do** has "Answer the spec" with an
  **Answer** button. (To pull at once: **Runs**, **Check now** on its glass pane.)
- **Say.** "The phone wrote it to a private GitHub repository; the engine pulled it and
  started a run. From here the engine is scripted, as the cloud up here says."
- **Fallback.** Nothing after 30 s: **New idea** in the side rail, type the same sentence
  in **Raw**, press **Shape** (Ctrl+Enter). Do not press **Send**: it approves the spec
  without a layout. Go to the Dashboard. "The phone step did not come through; the same
  idea, typed here."

## 2. Approve the plan with a layout (45 s)

- **Click.** Dashboard, **To do**, "Answer the spec": **Answer**. The window **Approve the
  spec** opens: the document on the white sheet, the buttons on the glass pane at the left.
  Page 1 shows the spec ("Scripted app"), **The app at a glance** and one question. On the
  pane: **Next: how it is built**. Page 2 shows three rough layouts on the sheet: tap one
  (it says **Picked**), then **Approve** on the pane.
- **Appears.** The Dashboard comes back; "Answer the spec" has left **To do** and the bell,
  and the run moves on along the production line at the top.
- **Say.** "Nothing is built before I approve. The layout I picked goes to the builder."
- **Fallback.** The window does not open: answer from terminal 3 with
  `uv run factory answer <run id> spec --approve` and say so (no layout pick then).

## 3. Watch the build, checks and one fix round (45 s)

- **Click.** Dashboard, **Recent runs**, the new run. The run page opens: the glass pane at
  the left has the app's name and the run's, the run id under them, the status chip, and
  **Details** (**Stages** | **Trace**) with **Stage log** under it. The sheet at the right
  shows **Stages** with **Chart** chosen (the other choice is **Sequence**).
- **Appears.** The chart moves through Plan, Build, Checks and Review. Review finds one
  problem citing rule `demo-001` ("A page says what it is for in a visible heading at the
  top"), and the arrow goes back to Build. The run now waits in round 1 of the build.
  **Stage log** on the pane lists the same steps, newest first.
- **Say.** "The review found one problem against a rule I approved. The build goes back,
  at most twice."
- **Fallback.** The chart does not move: `uv run factory show <run id>` in terminal 3
  lists the same steps.
- **Clock.** From **Approve**, step 4's kill has 120 s. After that the run stops as
  interrupted; step 4 still works the same way, but say so.

## 4. Kill the engine and resume (60 s)

- **Click.** Terminal 3: Enter on `pkill -9 -f 'bin/factory serve'` (typed in advance).
  Terminal 1: `FACTORY_SCENARIO=learn-loop uv run factory serve`. Desktop: the bell gets a
  count; open it and tap "Resume the run" (or, on the Dashboard's **To do**, **Resume**).
- **Appears.** The engine dies with SIGKILL. "Resume the run" resumes the run and opens its
  page. The chart goes on from round 1's build, then checks, then review, and waits at the
  result approval: the pane shows "Answer the result" with **Answer**. Round 0 is not
  redone: `uv run factory show <run id>` lists `build r1 a1: killed`, then
  `build r1 a2: ok`, and round 0's steps once.
- **Say.** "Every step is saved to SQLite as it finishes. After a restart it carries on
  from the step that did not finish and never repeats a finished, paid one: hard rule 5.
  I press Resume; it does not restart by itself. The restart also switched the script
  for the next step; that is a demo setting, not part of recovery."
- **Fallback.** No "Resume the run": click the cloud in the title bar (it refreshes the
  connection); then `uv run factory resume <run id>` in terminal 3 (same exports).

## 5. Correct one thing and approve the rule (60 s)

- **Click.** On the run page, "Answer the result": **Answer**. The window **Approve the
  result** opens; on its glass pane, under **Or correct it**: **What should change** "Say
  on the page what it counts"; **Why** "I opened it and could not tell what it was for".
  **Correct**. Side rail, **To-dos** (it has a count): the to-do marked **Request**, "Say
  what the page is for.", scope `wording`: **Decide**, then **Approve** in the dialog
  **Decide on a rule**. That one only: leave the request "Use the browser's own form
  controls…" (`demo-009`, scope `components`), which ships with the demo rulebook. Then
  **New idea** in the side rail, "a reading log" in **Raw**, **Shape** (Ctrl+Enter); when
  **Brief** shows the spec, **Send** (Ctrl+Shift+Enter). The new run's page opens with the
  chart.
- **Appears.** The dialog shows Jan's reason under **Why**. In the second run the review
  cites `learned-001` and the build goes back (twice in this script). When it waits,
  **Answer** on its pane: the result shows **Review findings left (0)**.
- **Say.** "My reason became a proposed rule. A model wrote the wording; only I can make
  it count. Before I approved it, a finding citing it was dropped. Now the next app is
  held to it before it reaches me."
- **Be exact.** The scripted builder does not read rules, so "gets it right" here means
  the review applied the rule and the build was fixed before the result approval. In a
  live run an approved rule also reaches the builder through Shape: approved taste rules
  go into the spec (`prompts.shape_rules`, called from `nodes.shape`). Whether a live
  builder follows a new rule on its first try was not measured. **Send** approves the
  second spec as it stands; it has no layout pick, which step 2 already showed.
- **Fallback.** The rule is `learned-002` (the folder was not fresh; the id shows in the
  **Rulebook**): approve it anyway; the second run shows the finding dropped, not a fix
  round. Say so, and show the rehearsal's run.

## 6. One slide of numbers (45 s)

- **Click.** Switch to the slide ([demo-numbers.md](demo-numbers.md)).
- **Say.** "Five questions, each with a frozen case set and three repeats. The baseline
  came first. Every change has a row: what it fixed, what it broke. One made things worse
  and was reverted. App Factory does not build better than a plain agent loop. It builds
  with control: it refused every false 'done', and the plain loop accepted every one."
- **Fallback.** The slide is a page in the repository; open it in the browser.

If everything fails: play the showcase recording (appendix C), then show the slide.

---

## Appendix A. Preparation, the morning of 16 December (30 minutes)

1. **Pull and build.** `git status` clean, `git log -1` is the rehearsed commit.
   `export PATH=$PWD/engine/.venv/bin:$PATH`, then `just desktop-build` (starts faster
   than `flutter run`).
2. **Rehearse once** in a throwaway data folder, steps 1 to 5. Delete that folder.
3. **A fresh demo data folder**, so that the correction's rule is `learned-001`, the ideas
   watermark is new and the auto-start count is 0. From `engine`:

   ```bash
   export FACTORY_DATA_DIR=$HOME/factory-demo FACTORY_MODE=scripted
   rm -rf "$FACTORY_DATA_DIR" && mkdir -p "$FACTORY_DATA_DIR"
   touch "$FACTORY_DATA_DIR/gate-build-r0"
   FACTORY_SCENARIO=happy uv run factory run "a tip calculator" --auto-approve
   ```

   The last line makes one delivered app, so the desktop opens on the Dashboard, not the
   setup checklist. Do not correct it: that would take `learned-001`.
4. **`.env`** has `FACTORY_IDEAS_REPO` and a read-only `GITHUB_TOKEN` for it (see
   `.env.example`). Nothing else in `.env` matters in scripted mode.
5. **Terminal 1, the engine** (from `engine`), started **before** the phone sends
   anything (its first poll sets the ideas watermark):

   ```bash
   export FACTORY_DATA_DIR=$HOME/factory-demo FACTORY_MODE=scripted
   export FACTORY_IDEAS_AUTOSTART=1 FACTORY_IDEAS_POLL_SECONDS=15
   FACTORY_SCENARIO=slow-build uv run factory serve
   ```

   It prints `serving the local API on 127.0.0.1:8765`. Auto-start starts at most 5 runs a
   day (`FACTORY_IDEAS_DAILY_RUNS`).
6. **Terminal 2, the desktop** (repository root): `export FACTORY_DATA_DIR=$HOME/factory-demo`,
   then `desktop/build/linux/x64/release/bundle/app_factory_desktop`. It reads the token
   from `$FACTORY_DATA_DIR/api-token`. In **Settings**, **This app**, turn **Full view**
   on: the **Runs** tab, with **Check now**, is only in the full view. Check: the cloud in
   the title bar is struck out in amber and its tooltip reads **Scripted — no model, no
   cost**; the tip calculator is under **Recent apps**; the glass pane of **Runs** shows
   "Ideas from the phone: ... · starts runs by itself".
7. **Terminal 3** in `engine`, same exports, with `pkill -9 -f 'bin/factory serve'` typed
   and not sent. Put the `learn-loop` restart line in terminal 1's history.
8. **Phone.** App open, speech model loaded (the silver mic is not dimmed, and its label
   reads **Speak**, not **Download the speech model**). In its **Settings**: **Ideas
   repository**, **Check** passes, and it is the repository in `.env`; **AI**, **Test
   connection** passes.
9. **Network.** `git ls-remote` on any repository works. If the phone shapes on Jan's own
   server, the phone must reach it from the venue.
10. **Screen.** Desktop large, terminals small on the same screen, sharing tested, the
    slide open in another window, the recording ready to play.

## Appendix B. Scripted mode, and what can go wrong

**Why scripted.** A live review does not always find something (recall 41% on the
OpenRouter baseline, evaluation B), a live run takes two to three minutes on Jan's server
(`evals/C-20261212-0037-full-5895eac9.md`), and the server takes one request at a time.
Live on Jan's server ($0) is possible for every step: start the engine without
`FACTORY_MODE=scripted`, with `.env` set for the local server; the cloud then turns cyan and
its tooltip reads **Live — local server**. Use it for the recording, or after the six steps
if time is left.

**What scripted mode is.**

- `FACTORY_MODE=scripted` (the default when `.env` says nothing) replaces every model
  with fixed replies. An environment variable wins over `.env`.
- `FACTORY_SCENARIO` is read once, when the engine starts; changing it needs a restart.
- `slow-build` ([`scenarios.py`](../engine/src/app_factory/scenarios.py)): as `happy`, whose
  review of round 0 cites `demo-001`, so the build goes back once. Each build round waits
  for a file `gate-build-r<round>` in the data folder. The demo creates `gate-build-r0`
  and never `gate-build-r1`, so round 1 waits, at most 120 s (`GATE_SECONDS` in
  [`plugs.py`](../engine/src/app_factory/plugs.py)), then the run stops as interrupted and
  can still be resumed.
- `learn-loop`: the reviewer cites `learned-001` in rounds 0 and 1, nothing in round 2.
  While `learned-001` is missing or only proposed, the finding is dropped (hard rule 8).
- In every scenario the learner drafts "Say what the page is for." (scope `wording`),
  with the reason Jan types. In a fresh data folder that is `learned-001`.
- The scripted builder writes a placeholder page; the scripted checks only test that
  `index.html` exists. There is no screenshot.

Run on the command line on 12 December, on a fresh data folder: `slow-build`, approve,
kill during round 1, resume under `learn-loop`, correct, approve `learned-001`, a second
run. The second run went build, review three times and stopped at the result approval
with nothing left.

| What | Sign | Do this |
| --- | --- | --- |
| The idea does not arrive | No bell count after 30 s; Runs' glass pane says the check failed | **Check now** on Runs; still nothing: step 1's fallback. |
| The idea arrives, no run starts | Apps (and Runs) list it under "New ideas from the phone" | **Start** there. Auto-start was off, or 5 runs were started today. |
| The phone cannot shape | **Shape** spins or errors | Its model server is not reachable from the venue. Type the idea on the desktop. |
| The setup checklist shows | A checklist instead of the Dashboard | The folder has no app: **Continue to App Factory**. Next time, seed as in A.3. |
| The gate ran out | Interrupted before the kill; the run page shows "Interrupted at Build" with **Fix & restart** and **Delete** | Kill and restart anyway; **Resume** in To do works the same (or **Fix & restart**, then **Restart**; never **Delete**). Say it stopped on a 120 s demo limit. |
| The kill missed | `pgrep -af 'bin/factory serve'` lists a process | Run the `pkill` line again. |
| Address in use on restart | No `serving` line; an error about port 8765 | An old engine is alive: `pkill -9 -f 'bin/factory serve'`, restart. |
| No "Resume the run" | The bell and the Dashboard's To do show nothing | Click the cloud in the title bar (refresh); then `uv run factory runs` and `uv run factory resume <run id>` with the same exports. |
| A to-do "Mark the idea done in the ideas repo" | After step 5's **Correct** the first run is delivered, and its idea came from the ideas repository | Leave it, or open it and press **Not now**. **Approve** would write to the ideas repository; the demo's token is read-only. |
| The desktop does not see the engine | Errors on every page | Both terminals must export the same `FACTORY_DATA_DIR`. Restart the desktop. |
| The desktop freezes | | Start it again from terminal 2. The engine keeps the run. |

## Appendix C. The showcase recording (brief section 12)

The showcase entry carries the pitch, one picture (a phone and a screen), the diagram and
a recorded run from spoken idea to finished app.

- **One live run** on Jan's own server ($0): the spec is written from the spoken idea and
  the app is really built. A recording can be redone, so it needs no scripted safety net.
  Keep the cloud in the frame, with its tooltip **Live — local server** shown once.
- **The run:** on the phone **New Idea**, speak into the silver mic, **Shape**, **Send**;
  the run on the desktop; Dashboard, **To do**, **Answer** ("Answer the spec": both pages,
  pick a layout, **Approve**); **Recent runs**, the run, the chart through build, checks and
  review; **To do**, "Approve the result", **Approve**, then **Accept** on the glass pane;
  the app's page (**Recent apps** or **Apps**), where **Run** opens the finished app in the
  browser; use it once. If "Mark the idea done in the ideas repo" shows, **Not now**
  leaves the ideas repository as it is.
- Use a separate data folder, so the demo folder stays fresh.
- Nothing private on screen: not the ideas repository's name, a token or a server
  address. Keep the Settings page closed.
- Waiting can be cut in editing; say on screen where.
