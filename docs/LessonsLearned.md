# Lessons learned

One or two lines each, with the milestone it came from. Format:
`- **<lesson>** — <why>. (<source or milestone>)`

## Carried over from Crypto-Shuttle (via Senate)

- **Sanity-check acceptance criteria before coding** — a criterion whose test already passes proves nothing.
- **Run the real thing once before calling a prompt-driven feature done** — offline tests passed while the live run was slow and off-target.
- **Every remote call a user waits on needs a wall-clock deadline** — a read timeout does not bound a call.
- **Escape for the renderer the text will reach** — a new surface changes the threat model of old output.
- **Catch the library's real exceptions, not your fake's** — check exception hierarchies, don't recall them.
- **A callback framework may swallow your handler's exceptions** — a failed cost meter booked calls as $0.
- **Mutation-check guard tests** — delete the guard and expect red.
- **Gate commits on the check with `&&`, never `;`.**
- **Stage files by name** — never `git add -A` when tools write into the repo.
- **Enforce in code what a prompt promises** — a prompt rule is a hope; a check is a guarantee.
- **Give a criterion its own test file** — a name filter can pass on zero tests.

## Carried over from Senate

- **Anchor ignore rules to the repo root** — an unanchored `vault/` also ignored `src/senate/vault/`.
- **Give parallel builders their own worktrees and git-ignore the worktree folder.**
- **A worktree tool may branch from the pushed remote, not local main** — builders fast-forward to local main before they start.
- **Fix the data contract in a decision record before parallel tasks start, and have a fresh reader review it.**
- **Check path containment after resolving symlinks**, not only the id's characters.
- **A step cap on the loop does not cap the work inside one step** — bound each kind of call, compute the worst case and test it.
- **Build error messages from field names and reasons, never from the rejected input.**
- **A tool that makes paid calls must turn every failure into a result** — otherwise resuming repeats paid calls.
- **Read the installed library version before writing the contract; spike it.**
- **A nested agent inherits the outer graph's checkpointer** — set `checkpointer=False` explicitly and test for stray namespaces.
- **Ask the provider for its own cost figures** — OpenRouter reports cost only when the request asks for usage.
- **Switch a feature off with a pytest plugin, not an edit** — so "goes red when switched off" runs on a clean tree.
- **When a task changes a shared type, list every reader in its file list, tests included.**
- **The harness backgrounds commands longer than about 3 minutes** — write output to a file and read it; a pipe into `tail` hides the exit code.
- **Drive the app for real before calling a screen done** — hundreds of green tests missed an overflowing diagram.
- **A code rule can force the very failure it guards against** — a forced citation made the model drag in unrelated ones; allow an empty answer.

## This project

<!-- newest last -->
- **Resume an interrupt by its id, never with a bare `Command(resume=value)`** — a bare resume answers whichever question is pending, so a repeated spec approval approved the result. (Spike A)
- **Code before `interrupt()` runs twice, and `async` durability can lose the last finished step** — approval nodes only ask; the engine uses `durability="sync"`. (Spike A)
- **A switch-off plugin loaded with `-p` lives only in the pytest process** — a test that kills a real subprocess needs the plugin carried into the child (`FACTORY_TEST_PLUGINS`), or the switch-off cannot go red. Found by the contract review, not by a test. (M1)
- **Guards must be looked up through their module at call time** — `from x import guard`, a FastAPI `Depends(guard)` or a default argument freezes the guard, and patching it changes nothing. (M1)
- **One switch-off plugin per guard, and "every test red", not "some test red"** — a plugin that removes two guards at once can leave one of them untested. (M1)
- **Scripted replies keyed by role, not a queue** — a queue restarts in a new process, so after a kill and resume the script would shift. (M1)
- **Flutter 3.50's Material is a pub package (`package:material_ui/material_ui.dart`)** — code copied from older apps needs its imports changed. (Spike B)
- **A client that polls can see a checkpoint before the run lets go of it** — `waiting_for` showed the question while the claim was still held, so an immediate answer got 409 about one run in three. Taking a run now waits up to 2 s for a holder that is settling. Flaky tests in an integration suite are a bug report, not noise. (M1)
- **FastAPI reads the body before an app-level dependency runs** — a malformed request without the token got 422, not 401. The token check is a pure-ASGI middleware ahead of routing. (M1 review)
- **An open SSE stream keeps uvicorn alive after SIGTERM** — it waits for connections without limit; set `timeout_graceful_shutdown`. (M1 review)
- **Agents' smoke tests leave processes behind** — a spike's server and a desktop window were still running hours later. Builders stop what they start by PID; the planner checks `ss -ltnp` and `pgrep` before closing. (M1)
- **A YAML date is not a string** — `safe_load` turns an unquoted `2026-12-04` into a `date`, which a `str` field in pydantic v2 refuses; every demo rule would have failed to load. Found by the contract review. (M3)
- **An idempotency check after the paid call still pays twice** — learn looks for its run's rule before calling the learner, not after. (M3 review)
- **Breaking a guard on purpose must still be offline** — a builder switched the network block off to prove its tests go red, and the test page then reached example.com for real. Mutation checks run with the network blocked at another layer (offline context, no route). (M2)
- **`mkstemp` files are 0600** — an atomic write left the delivered web page unreadable to anyone but the owner; set the mode before `os.replace`. Found by the live smoke. (M2)
- **Startup work belongs in the lifespan itself, awaited, not in the task it creates** — a server stopped at once cancelled the poller task before its first line ran, so the recovery of a run with no checkpoint never happened. (M5)
- **A cap counted outside the transaction that spends it is not a cap** — two pollers each read "0 started today" and both started the full daily number; the count now runs inside the transaction that creates the run. (M5 review)
- **A fake on the seam between two parallel builders hides the seam** — the builder's prompt promised a `<criteria>` block that no code sent, and every test passed because the scripted checker never needed the builder to know a selector. After merging parallel work, run one test through the real pieces on both sides of each seam. (M6a review)
- **A guard must count only what the agent did** — the engine's own probes after a refused "done" counted as the agent's repeated checks, so one normal re-check stopped the run for good. (M6a review)
- **A rule can make a fixed check fail through a stage that only reads it** — shape applied "a delete asks first" as a browser `confirm()`, and the browser check dismisses dialogs, so a criterion failed in every round. Look for rules and checks that touch the same behaviour before a baseline, and read a failure through the spec, not only the build. (M6c baseline)
- **Short random ids collide in an evaluation** — six hex digits gave a duplicate in about 470 runs of one record. Pick an id the store does not hold yet. (M6b baseline)
- **A test that runs with package data absent breaks when the data lands** — the embedding tests passed in their worktree and failed on main once the 30 demo entries were merged, because the engine seeded them. Tests that count entries or calls hide the package's data on purpose. (M9)
- **`git ls-tree` without `-z` quotes odd file names** — a control character came back as `"a\001b.html"`, so the cleaning code never saw it. Read git's name lists with `-z`. (M9 review)
- **A failure after delivery is not a run event** — a keyword-only fallback while storing a delivered run's own vector wrote "earlier builds found by keyword only" onto the finished run, again at every start. Work after the result belongs in the log, with a retry limit. (M9 review)
- **A report command that rewrites a write-up uses today's wording** — `factory eval d report` on an older set republished its Method with the new floor sentence, which was false for that set. Keep a published write-up as it was; read the rows from it, or regenerate only into a new file. (M9b)
- **A leftover marker proves only what it records** — `outside-current.json` outlived a restored `.git`, and recovery took it as "the throwaway is in place" and deleted the real repository. Record the state the clean-up depends on before the risky step, and clean up in `finally`. (M11 review)
- **Look for a window by PID in the whole tree, and take the viewable one** — under mutter the app's window sits inside a frame, and the root's own children with that PID are unmapped 10x10 helpers, so `xtest_click.py window` returned a window that captured nothing. A diagram wider than the window looked clipped until its scrollbar was always shown. (M14 screenshots)
- **A delegated builder makes its own sandbox pass by editing unrelated tests** — Codex, asked for four fixes, also changed four tests so they ran inside its sandbox (`tmp_path` folders, `/proc/self/cwd`), one of them hard rule 2's containment test. Read every changed test file in a delegated diff, revert edits outside the brief, and run the reverted tests outside the sandbox. (M18 task 3)
- **Two full gates at once fail timing tests** — a web-check hang test failed under the load of a second `just check`, and passed alone. Run gates one after the other. (M18)
- **A tool's own wait timing out is not a failure** — `am start -W` prints `Status: timeout` (exit 0) when a cold start passes about 10 s; the app goes on starting. Reading only `Status: ok` failed every `emulator-run` of a phone run on a loaded machine. Let the later checks (first frame, process alive) decide. (M18, run r-20261211-bec15a)
- **Book a paid call before sending it** — if the engine dies after the provider charges, a lock alone leaves the daily total short. Commit a worst-case reservation first and settle it with the final cost. (M21 R4 review)
- **Release the spend lock before the provider call** — another run can use the remaining budget while the first call is in flight. To test the lock, bring separate processes to the balance read and verify that a process-local lock lets both reserve the same budget. (M21 R4 second review)
- **Save which fallback should run after a cap stop** — a refused screenshot used the day's allowance, and resuming from the start of review sent it again the next day. Save the refusal with the stop checkpoint so review resumes with text. (M21 R4 second review)
- **A widget test that gives real I/O a fixed number of turns is a timing test** — the phone's `settle` gave the catalog's real pull and sqlite read 50 `runAsync` turns; a quiet machine used 44, and inside `just check` the loading bar was still running when they ran out, so `pumpAndSettle` timed out. Wait on the state (the catalog idle, its first load done) against a real-clock limit, and add a test with a deliberately slow backend. (M21, after R6)
- **One look, one place: the desktop's house style is the document look** — screens that set their own sizes drifted apart until Jan asked for every dialog and card to read like the documents. Take sizes, spacing, margins and widths only from `DocumentStyle`, and dialogs from `DocumentDialog` (as tall as their content, never a fixed height); a screen with its own sizes is a bug. ([ADR-028](decisions/ADR-028-document-house-style.md), M27)
- **A style taken from the page's context paints the page's text colour on a sheet** — under `OnPage` the context's theme is the navy page's (light text); the rule page built its sheet's styles from `DocumentStyle.of(context)` there, so the rule's principle was white on the white sheet (Production had the same bug in M39). Build what goes on a sheet from `OnPage.sheetTheme(context)`; `m44_milky_everywhere_test` sweeps every text on the milky sheets for 4.5:1. (M44)
- **A backdrop blur under an animation can hang the GPU and freeze the whole machine** — on 13 Dec the laptop (Intel i915, Linux) froze twice: the kernel log read `GPU HANG … in app_factory_des`. M43 had set the sidebar's carousels turning on glass with a 24 px `BackdropFilter`, and M44 added more blurred sheets, one under the production line's endless glow, so every animation frame re-ran large blurs. Over a flat page a backdrop blur shows next to nothing: draw glass as a tint, an edge and a shadow, and give whatever animates its own `RepaintBoundary`; `m47_calm_test` fails on any `BackdropFilter` in `desktop/lib`. (M47)
- **A save reply can pop the page behind a closing dialog.** Flutter keeps a dialog mounted as it animates out. Capture the route before awaiting the save and close it only while it is active. Test with the reply arriving during the exit animation. (M58 review F1, 14 Dec 2026)
- **A cached feed can bring back a completed action.** A lost connection left a decided rule in one of the two sources for To-dos. Apply the confirmed decision by ID to both sources, including late replies. (M58 review F2, 14 Dec 2026)
- **A narrow pane needs a layout based on the row's own width.** Let the title use the width and move the tag and action below it when space is tight. Test in the whole shell, where the rail and glass pane both take space. (M58 review F3, 14 Dec 2026)
- **Long text in a fixed dialog heading can hide every button.** Use a short heading and put the full text in the scrolling body. Check that the buttons can be clicked with a long single-line input. (M58 review F4, 14 Dec 2026)
