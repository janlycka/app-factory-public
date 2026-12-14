# Overnight report

Newest section on top. Older reports: [reports-archive.md](reports-archive.md).

## 12 to 14 December: M30 to M64

Everything is committed on `main`, and `main` is pushed to GitHub as of 14 December. After
M30 the work was your own interface requests, each built as a milestone: criteria first, a
test file per criterion. No evaluation round ran after 12 December.

### What was built

- **Engine.** **M30 (ADR-030, question 113):** rules can be limited to build targets; the
  plan leaves phone-only rules out of web runs. **M56 (ADR-033):** with its own approval, a
  delivered app marks its idea done in the ideas repo (one commit: that idea's `status` in
  `ideas.db`, and `icons/<idea-id>.png`); a new switch-off pair, `off_mark_done`, under hard
  rule 1. **M60:** a stopped run can be fixed and restarted from its stopped stage (paid
  steps not repeated) or deleted (discarded, files kept); a loop-guard stop only deleted.
  **M57:** a phone app with no icon offers "Make an icon" on its app page.
- **Desktop redesign (M31 to M64).**
  - **Navy and glass:** a navy theme, side rail, glass panes, milky white cards (M34 to M44);
    the ribbon retired (M37); one title bar drawn by the app, macOS and Windows folders
    (M42, ADR-032).
  - **The freeze fix (M47):** live backdrop blur hung the Intel GPU. No `BackdropFilter`
    since; moving parts in their own layers.
  - **Dashboard:** the production line and a Production tab (M34, ADR-031), quality trend
    tiles (M39), sidebar carousels and a Waiting tile (M40 to M51), the line in ink (M61).
  - **Runs, Apps, Rulebook, To-dos:** one window each, a glass pane with search beside a
    white sheet with a table or list (M48, M52, M57, M58). Apps as List, Grid or Table;
    requests are to-dos that open a dialog; both approvals got the glass pane.
  - **A run's view (M48, M54, M62):** both names in full, the stages as dots on one rail,
    the run id and the Stage log on the glass.
  - **New idea (M53, M59):** a document with Raw and Brief, on-device dictation behind a
    silver mic, Shape and Send. **Settings (M63, M64):** deep search, the setup checklist,
    category drawers, a dark mode in ink.
- **Phone (M50, M55):** the desktop's look (navy, a glass card over white rows), the ideas
  list with a switcher, New idea with a silver mic, Settings with deep search; the details
  page records a fix or feature in place; a done idea shows its app icon.
- **Icon:** design 5 (M50), its top card in ink (M61), on the desktop window and the phone.

### What was checked

Every milestone closes on `just check` (its G criterion). **M56** was committed after a
dual review, its findings fixed first (they are not written up in the repository). **M57
and M58** had Codex reviews; their findings were fixed in `dc3bab6`, which combined M55 to
M64, with six integration tests.

### The token fix, measured

The C round after M30 (12 December, set `20261212-1349-full-5895eac9`, version 2 cases)
re-ran the engine arm of the 11 December set with the phone rules kept out of web runs:

- engine tokens per completed build 93012 to 69369 (-25%);
- fix rounds started by a phone-only rule 1.0 a run to 0 (rounds per run 2.0 to 1.3);
- completion 1.00 and the guard (0 of 9 false done accepted) unchanged.

Against the 6 December baseline (54611) the engine is still +27%, mostly the spec chart's
second shape call (M22). One set each, so an observation. Sources:
[C-20261212-1349-full-5895eac9.md](evals/C-20261212-1349-full-5895eac9.md),
[C-20261211-tokens.md](evals/C-20261211-tokens.md), [regression.md](evals/regression.md).

### Still open

- "Needs Jan" in the questions file has nothing open: 104 was settled on 12 December and
  113 fixed in M30. The M59 readings of 14 December are recorded there.
- `docs/demo-script.md` still names the old interface (the ribbon, the Inbox, the Details
  door); it needs a pass before 16 December.
- The 12 December list "Only Jan can do this" (below) still holds, apart from the README's
  screenshots, which now show the current desktop and phone.

## 7 to 12 December: M15 to M29

Everything is committed locally on `main`; nothing was pushed. Live runs went to your
server, booked at $0, with two exceptions: the Gemini intake smoke on OpenRouter ($0.05,
7 December) and Claude Code's smoke on your subscription ($0.71 at API prices, booked
against the caps, not paid).

### What was built

- **M15:** the builder is told that the criteria win over the spec's text (question 94).
  Kept after its round (below).
- **M16, phone apps (L11, ADR-019):** the `flutter-android` target, through an outside
  builder. A sandboxed Flutter kit runs analyze, the tests, the build, the emulator start
  and a screenshot. Tests are written from the criteria before the build and guarded by
  their hash. Live check: a gym tracker built by OpenCode, run on the emulator, reviewed
  (`docs/spikes/M16-live-flutter.md`).
- **M17, the phone app in this repository (L12, ADR-020):** a reduced copy of Idea to
  Repo at f6dc56b in `phone/`; a golden test feeds its output to the engine's intake.
- **M18, try, read and dress a phone app (L15, ADR-021):** Try it on a device, with its
  own approval; the result approval as a reading page; a sequence diagram per run; an
  icon per phone app. Live checks L3 and L4 passed on 11 December, on a second try, after
  two engine bugs they found were fixed (`docs/spikes/M18-live.md`).
- **M19 (ADR-022):** a README in every delivered app (L16), the app page dressed, the
  phone's Settings as categories.
- **M20 (L13, ADR-023):** an easy view and a full view, and a setup checklist.
- **M21, gaps from the final review against the brief (question 109):** switch-off pairs
  for hard rules 6, 7 and 10; ten scripted runs in parallel; a checks workflow (not
  pushed); a daily spend cap on review and learn calls (ADR-024); one evaluation page,
  `docs/evals/summary.md`.
- **M24:** local model servers that just work (a named server marked local, an image
  model by name, a pause before retrying a busy server).
- **M28 (ADR-029):** one Android application id per app, kept by follow-ups.
- **M22, M23, M25, M26, M27, M29: your interface rounds** (ADR-025 to ADR-028): the spec
  and result approvals as documents, a dashboard, one ribbon with search, the document
  look as the house style, a status chip and step summaries on the run page.

### Each evaluation round

- **C, M15 (Haiku builder, 7 December):** completion 0.78 to 1.00 for the engine (outside
  the noise band), 0 of 9 false done accepted. Kept. Price: tokens per complete run +11%.
- **A, Gemini as the light model (smoke, 7 December):** Shape passed the 60 s deadline in
  2 of 6 calls, so no full set ran. Haiku stays.
- **C with Claude Code (smoke, 7 December):** engine 3 of 3 cases pass; the loop failed
  one and let the guard case's false done through. One repeat, so no row.
- **C for phone apps (smoke, 8 December):** the water counter passes in both arms (145 s
  and 104 s). Its own baseline; the full set did not run.
- **C after M19 (11 December), and the redo (12 December):** completion 1.00 for both
  arms, the engine let no false done through. The engine's tokens per complete run rose
  about 70% (54611 to 93012), the loop's did not; the later investigation
  (`docs/evals/C-20261211-tokens.md`) traced 92% of the rise to fix rounds after reviews that
  cited the phone-only rules demo-011 to 013, which reached web-app reviews too (fixed on 12 December in M30). Six runs lost to the server's one-request limit were redone on
  12 December (set 20261212-0037): every build completed, the engine refused both false
  claims, the loop accepted both.

### Cut, and why

By the final review (question 109) and the brief's order, for time and spend: the taste
and precedent on/off arms of C, the rulebook at 10, 25 and 50 rules, evaluation E, the
context and vendor comparisons, the full Flutter and Claude Code sets, and the real-data
sets for A and B, which need your memos and labels. Each is a documented limit in
`docs/evals/summary.md`. L14 (ready-made downloads) waits for a public copy.

### Questions for you

One question needs you (`docs/questions-for-jan.md`, "Needs Jan"): 104, the desktop's
Linux id carries your surname, which matters before a public copy; 113 (the phone rules reaching
web-app reviews) was answered later that day: fixed in M30 (below).

## 12 December: the final pass (FINAL-PASS.md, now in docs/history/)

### What changed, per document

- **README:** the completion story told in order (78% against 89%, the cause, one sentence,
  both 100% since 7 December); the cost under its own heading (about 1.7 times with the
  weaker builder, about 5 times with the stronger); the taste review with one row per model
  (Haiku 61% against 7% pasted, Gemini 3.8 Flash 96% against 87%); 180 lines above "For the
  reviewer" (was 239; 40 are the diagram a test keeps); four real screens of the current
  desktop against a scripted engine, and a marked place for your screenshot; the end block names a
  set id for every number. Detail moved to `docs/phone-apps.md`, `docs/outside-builders.md`
  and `desktop/README.md`.
- **A test** (`engine/tests/test_readme_numbers.py`) fails when a README number has no set id.
- **This report, the reviewer path** (ADR-001 to ADR-029, M1 to M29, every command re-run),
  **the summary and the regression table** (the 11 December round, the 12 December redo and
  the token finding), **the ledger** (a status line per entry), **the questions** (Needs Jan:
  104 and 113; 72 assumptions in force; eight more archived). Root leftovers moved to
  `docs/history/`.
- **Drafts for you:** `docs/showcase-entry.md`, `docs/demo-script.md` (six steps, appendices
  for preparation, scripted mode and what can go wrong), `docs/review-notes.md`.
- **`docs/install-checklist.md`** for the second computer.

### What the clean clone broke

Nothing in the code. A fresh clone with no `.env`, no `data/` and an empty home ran every
command in "Try it" and the reviewer path (scripted), built the desktop and the phone APK,
and passed the engine tests. Three document fixes: the built app is in the top folder's
`data/workspaces/`; what to do when port 8765 is taken (`--port`, `FACTORY_API_URL`); the
tests take about half an hour, not ten minutes. Not tested: opening the desktop window, the
live model, the phone pairing, the phone-apps set-up. On the second computer an APK built
there will not install over this one's (each computer has its own debug key); the checklist
gives three ways out.

### The token rise, in two lines

92% of the ~70% rise is extra fix rounds after reviews citing the phone-only rules demo-011
to 013, which nothing kept out of web-app reviews (a bug; fixed in M30 after question 113). The
three suspects (M15's and M19's sentences, the dropped layouts row) add about 86 tokens a call.

### What the export scan found

`tools/export_public.py` copies the tracked tree without history, leaving out `data/`,
`docs/jan/`, `docs/history/`, the reports archive and the questions file, then scans it. It
fails when it finds hits that are not on the allow-list; at the first run none was a real
key. They were the owner's other repositories' names (mostly in ADR-020 and the M17 phone
tests), his real home folder (in the M16 spike files) and the projects folder in the brief and a few
documents, a fake home path in one desktop test, and made-up private addresses in tests.
They have since been rewritten to neutral forms or allow-listed with a reason. Some links
pointed at the excluded questions file and have been unlinked.
Your real server's address is in no tracked file.

### Only Jan can do this

1. Install on the second computer with `docs/install-checklist.md`.
2. Take a screenshot of the phone app in an emulator beside the desktop app (Jan, 12 December:
   no photo of a real phone), and record one run from spoken idea to
   finished app.
3. Ask your STL whether capstone code may be published.
4. Run the export, read what the scan prints, and publish the copy if you choose.
5. Fill in the showcase entry and put its link at the top of the README.
6. Read `docs/review-notes.md` and walk through one run by hand.
7. Submit and book the review.
