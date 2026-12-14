# ADR-018: The Details door, rule cards, a model per stage, the trust number (ledger L7, L8, L10, L6)

- **Status:** accepted, 7 December night, after a fresh read-only review (fourteen
  points, all folded in; see "Review" at the end). Criteria:
  `docs/milestones/M14.criteria.md`.
- **Ledger:** L7, L8, L10, L6, in that order (KICKOFF-2 item 5), each in its smallest
  version. The phone's status line per idea is not built (no phone code tonight).
- **Extends:** ADR-002 (record, API, desktop), ADR-003 (rulebook), ADR-004 and ADR-008
  (model servers), ADR-006 (overrides), ADR-013 (apps), ADR-014 (layouts, `layout_picked`).
  Everything there holds unless changed here. Hard rules 1–11 are unchanged; section 7
  says where each one touches this work.
- **Runs after:** M11 task 2 (outside builders: a builder choice and a warning at the spec
  approval), which changes `api.py`, `runner.py`, `nodes.py`/`state.py` around the spec
  approval, `approve_spec.dart` and probably `models.dart`. Section 8 sequences around it.
- **Assumptions for Jan:** section 9 (A1–A6). The planner copies them into
  `docs/questions-for-jan.md` when it merges, with the next free numbers (other tasks are
  adding questions tonight, so the numbers are not fixed here).

## 0. What exists today

- **Record** (`record.py`, schema 7): `model_calls` has one row per model call: `stage`,
  `round`, `attempt`, `role`, `model_id`, `server`, `at` (when the call **started**),
  `duration_ms`, `outcome` (`ok`, `deadline`, `error`), `input_tokens`, `output_tokens`,
  `cost_usd` (NULL when unknown, hard rule 7), `cost_status` (`reported`, `estimate`,
  `unknown`, `scripted`, `local`), `error` (a class name). Tool calls are **events** only:
  `tool_call` with `{tool, outcome, duration_ms, path?, chars?}` (`nodes.build.on_tool`;
  `path` is a hash), its `at` written when the tool **ended**. `build_steps` holds tool
  names per step. `approvals` holds every answer with `by` (`api` from the desktop, `cli`,
  `cli-auto` from `--auto-approve`). `rule_status` holds every status the engine wrote for a
  rule, with the `run_id` of a learned rule's `propose` row. `layout_picked` events hold
  `{name, origin_rank, adjusted, adjusts}`.
- **Not in the record, only in a run's checkpoint:** the plan (`plan.target`, the rule
  snapshots `plan.rules`, the accepted overrides `plan.overridden`).
- **Rules** (`rulebook.py`): `source.from` is `demo`, `hand` or `run <id>`; a learned rule
  has `example = {run_id, correction}` and `reason` = the person's words
  (`proposed_from`). `GET /rules` and `GET /rules/{id}` (the latter with `history` and
  `nearest`) serve them.
- **Models** (`config.ModelServer`): one server with two models, `builder_model` and
  `light_model`. Stages ask a provider for a slot: shape and layouts `light`
  (`nodes.py:276`, `:349`), build `builder` (`builder.py:808`, `plugs.py:212`), review and
  learn `light` (`plugs.py:333`, `:359`, `:496`, `:544`). `nodes._models` gives the
  run's provider (live: the server stored at the run's start, ADR-004 10.4). The scripted
  provider names its models `scripted-<slot>` and answers by role, not slot.
- **Desktop, mechanics on main screens today** (the list L7 moves):

  | Screen | Widget | What it shows |
  | --- | --- | --- |
  | Run view (`run_view.dart`) | `CustomPaint` key `diagram` (`DiagramPainter`) | the engine's graph: every node by id order, `retry` and `cap` edges, the fix-round loop drawn back from review to build |
  | Run view | `ListView` key `log`, "Stage log (newest first)" | every `stage_started`/`stage_finished` line with "(fix round N)", the stage's duration and cost, `run_started`, `done_refused` ("Build said it was done; criteria still failing: …") |
  | Run view | app bar | "Run r-…" (the run id) |
  | Result approval (`approve_result.dart`) | per-check `Text` lines | every fixed check by its engine name (`✓ loads`, `✓ console`…), passed or not |
  | Result approval | `Text` key `info-<name>` | `wireframe-order (for information)` |
  | Result approval | `Text` key `dropped` | "N findings were dropped: they cited no approved rule" (hard rule 8's inner working) |
  | App page (`app_view.dart`) | run row subtitle | the run id after status, cost and time |

  Token counts and the trace are on no screen today; the brief's Trace screen was never
  built (`run_progress.dart:19` already says model calls are "left to the Trace screen").
  Framework names appear only as the graph's node ids and retry/cap edges in the diagram.
  The spec approval is not touched here (M11 task 2 is changing it).

## 1. L7: the Details door

### 1.1 What stays on the main screens

Decisions and exceptions: what is waiting, what was assumed, why it stopped, what it cost.

- **Run view:** the status line (status in words, `now: <stage label>`, cost, "stopped
  because: …"), the **Answer** button, the "Criteria: 7 of 11" bar, and a list **"What
  happened"** (newest first) holding only these events: `waiting_for_approval`,
  `approval_given`, `layout_picked`, `guard_stop`, `run_stopped`, `run_finished`,
  `run_resumed`, `precedents_keyword_only`. Lines use the existing `eventLine` words.
  The app bar title becomes the run's request or idea (`summary.request ?? summary.idea`,
  one line, ellipsis; plain text, it is data), else "Run"; the run id moves to the
  Details screen. A **Details** button (key `details`, an `OutlinedButton`
  with `Icons.info_outline`, in the app bar) opens the Details screen.
- **Result approval:** "Build: …", "Built on: …", the headline "Checks: all passed / some
  failed / none ran", **only the failing check lines**, the criteria lines, the findings
  (unchanged), "Rules this run did not apply", the assumptions, the cost, Accept and
  Correct. A collapsed `ExpansionTile` **"Details"** (key `result-details`, closed by
  default) holds the passing check lines, the information-only lines (`info-<name>`, keys
  unchanged) and the dropped-findings line (key `dropped`, unchanged), and a button
  **"Open the run's details"** that opens the Details screen.
- **App page:** each run row shows status, cost and time; the run id moves to the Details
  screen.
- **Runs tab:** unchanged (it is the machine's list already; folding it away is parked).
- **Spec approval:** unchanged (M11).

### 1.2 The Details screen (new, `run_details.dart`)

`RunDetailsScreen(client, runId)`, title "Details: run <id>", two tabs:

1. **Stages:** today's diagram and today's full stage log, moved here as they are (same
   `DiagramPainter`, same `eventLine`, same `RunProgress` fold, live over `/events`),
   including fix rounds, durations, per-stage cost, `done_refused` and `run_started`.
2. **Trace:** the table of section 1.3, loaded once on opening, with a Reload button.

### 1.3 The trace: `GET /runs/{run_id}/trace`

Read-only, from the record; behind the token like every route; 404 (`RunNotFoundError`)
for an unknown run. New module `trace.py` (pure, `run_trace(record, run_id) -> dict`):

```json
{
  "run_id": "r-…",
  "items": [
    {"kind": "model", "start": "2026-12-07T01:02:03.004Z", "stage": "build",
     "round": 0, "attempt": 0, "what": "builder:r0", "model": "claude-sonnet",
     "server": "custom", "input_tokens": 5120, "output_tokens": 812,
     "duration_ms": 4210, "cost_usd": null, "cost_status": "unknown",
     "outcome": "ok", "error": null},
    {"kind": "tool", "start": "2026-12-07T01:02:07.300Z", "stage": "build",
     "round": null, "attempt": null, "what": "write_file", "model": null,
     "server": null, "input_tokens": null, "output_tokens": null,
     "duration_ms": 12, "cost_usd": null, "cost_status": "none",
     "outcome": "ok", "error": null}
  ],
  "totals": {"model_calls": 14, "tool_calls": 31,
             "input_tokens": 50210, "output_tokens": 6120, "tokens_missing": 0,
             "cost": {"known_usd": 0.0, "unknown_calls": 3}},
  "truncated": 0
}
```

- **Sources:** every `model_calls` row of the run (`Record.model_calls` gains `at`,
  `error`), and every `tool_call` event of the run. A tool item's `start` is its event's
  `at` minus `duration_ms` (the event is written at the end). Items are ordered by `start`,
  a model call before a tool call at the same instant, then by row id / event seq.
- **Outside builders (M11):** a run built by an outside builder has the engine's own
  model rows (shape, review, learn) and the outside builder's totals, but **no tool
  rows** for its build: the engine does not see its steps. Its totals row, if M11 books
  one in `model_calls`, is an item like any other; `what` is its role and its server
  `outside` if M11 names it so.
- **Cost:** `cost_usd` is copied as stored: NULL stays `null` with `cost_status`
  `unknown`; it is never turned into 0 (hard rule 7). A tool call has no model cost:
  `cost_status` `none`, `cost_usd` `null`. `totals.cost` sums known costs and counts the
  unknown ones, the same shape as `result_payload.cost`.
- **Nothing private:** no idea, spec, message, reply, tool argument, file name or path
  hash; `what` is the role or the tool name only (hard rules 6 and 10). `error` is the
  stored class name.
- **Size:** at most `TRACE_MAX = 2000` items, the first 2000 by `start`; `truncated` is the
  number left out.
- `EngineApi.trace(run_id)` (types.py), `Runner.trace` (checks the run exists, calls
  `trace.run_trace`), `GET /runs/{run_id}/trace` in `api.py`, the fake in
  `tests/fakes_api.py`.

### 1.4 The trace table on the desktop

One row per item, columns: time (local `HH:MM:SS`), stage (graph label), what (role or
tool), model (or "–"), tokens in/out ("–" when null), time taken (`formatDuration`), cost,
outcome. **Cost words:** `reported`/`estimate` → `$x` (4 digits under one cent);
`unknown` → **"unknown"**, never `$0`; `local` → "$0 (own server)"; `scripted` → "$0
(scripted)"; tool rows → "–"; a row whose server is `outside` (an outside builder's
totals, M11) reads "outside builder" in the model column and its cost words as above
("unknown" when it reported none). A failed outcome shows `outcome: error` in the error colour.
Above the table one line: "14 model calls, 31 tool calls, 50,210 tokens in, 6,120 out,
cost $0.12 + unknown" (the `Cost.label` words). When `truncated > 0`: "and N more not
shown". Horizontal scroll for narrow windows (no overflow).

## 2. L8: rule cards with their history

### 2.1 What is recorded from now on (schema 8)

`plan` writes three new `runs` columns with one idempotent `Record.set_plan_facts(run_id,
target, applied, overridden)` (an `UPDATE`, safe when plan runs again after a kill):

- `target TEXT`: `plan.target` (section 4 uses it);
- `rules_applied TEXT`: JSON list of the rule ids in `plan.rules` (in force for this
  build);
- `rules_overridden TEXT`: JSON list of the rule ids in `plan.overridden`.

`migrate` adds the columns with `_add_column` (and `stage_tiers`, section 3);
`SCHEMA_VERSION` becomes 8. Runs from before stay NULL: **not recorded**. No backfill from
checkpoints (assumption A3).

### 2.2 The card: `rule_cards.py` (pure, reads the record and the rule)

```json
"card": {
  "source": {"from": "run", "run_id": "r-…", "app_id": "a-…", "app_title": "Shopping list",
             "correction": "Put the add button next to the field", "date": "2026-12-05"},
  "applied_apps": 3, "overridden_apps": 1, "not_recorded_apps": 5,
  "since": "2026-12-07T00:10:00.000Z"
}
```

- **Source:** `from` is `demo`, `hand` or `run`. For `run`: `run_id` from
  `rule.source.run_id`; `correction` from `rule.example["correction"]` when the example is
  that dict (else null); the reason is already `rule.reason`; `app_id` and `app_title`
  from the record (`app_of(run_id)`, `apps.title`), both null when the record does not
  hold the run (then the desktop says "app not recorded"). Text is data: shown as plain
  text, never interpreted.
- **Applied in N apps:** the number of distinct `app_id` over runs with status
  `delivered` whose `rules_applied` holds the rule id (SQLite `json_each`). A rule "in
  force" for a build that was delivered counts once per app, however many runs.
- **Overridden in M apps:** distinct `app_id` over runs (any status) whose
  `rules_overridden` holds it: the person accepted the override at the spec approval.
- **Not recorded:** `not_recorded_apps` is the number of distinct apps with a delivered run
  whose `rules_applied` is NULL (built before M14); the same for every rule. `since` is the
  earliest `created_at` of a run with `rules_applied` set (null when none).
- `GET /rules` items and `GET /rules/{id}` gain `card`. The counts for all rules come from
  one query per request, not one per rule. Nothing here writes a rule file or a
  `rule_status` row, and nothing reads the counts to decide anything (hard rule 8).

### 2.3 Desktop

- **Rulebook list rows** (`rulebook_screen.dart`): under the principle, the source line
  and the counts line.
- **Rule detail:** the same two lines under the principle, above the existing fields and
  the existing status history.
- **Words** (in a new `lib/ui/card_words.dart`, not `words.dart`, section 8):
  - source `run`: "From your correction on Shopping list: "Put the add button next to the
    field"" (no correction text: "From your correction on Shopping list"; no app: "From
    your correction (app not recorded)");
  - `demo`: "Demo rule, written for App Factory"; `hand`: "Written by hand";
  - counts: "Applied in 3 apps · overridden in 1" (singular "1 app"); when
    `not_recorded_apps > 0` add " · 5 earlier apps not recorded"; when `since` is null and
    every app is not recorded: "Applied in: not recorded yet".
  - A rule without `card` (an older engine): neither line.
- No arrows between rules (ledger L8 "Not built").

## 3. L10: a model per stage

### 3.1 The setting

Four stages, as the ledger names them: `shape` (shape and layouts), `build`, `review`,
`learn`. Three tiers, mapped onto the **two** models a configured server has (assumption
A4):

| Tier | Slot asked for | Model on the server |
| --- | --- | --- |
| `cheap` | `light` | `light_model` |
| `balanced` (default) | the slot the stage asks for today | shape, review, learn: `light_model`; build: `builder_model` |
| `best` | `builder` | `builder_model` |

All four `balanced` is today's behaviour exactly. A third model per server is parked.

### 3.2 Stored where

- `<data>/stage-models.json` (`config.STAGE_MODELS_FILE`, `Settings.stage_models_path`),
  exactly the four keys, values `cheap|balanced|best`, at most 4 KB, written like
  `write_model_settings` (temp file, mode 0600, `os.replace`). No file means all
  `balanced`. A file that does not parse, or has a missing, extra or bad key raises
  `SettingsError(["stage_models"])` (or the bad keys' names) on read: `GET` answers 422
  as for a bad model-settings file, and a run is not started (the start answers 422).
- **Auto-starts with a bad file** (ideas and requests from the phone, `ideas.py`'s
  auto-start): the poll reads the tiers once before its loop; on `SettingsError` it starts
  nothing in that poll and appends one `autostart_refused {reason: "stage_models"}` event
  (new event type) with `dedupe_key "autostart:stage_models:<file mtime_ns>:<size>"`, so a
  bad file is recorded once, not at every poll. No run row is created and nothing is
  marked skipped: the ideas and requests stay waiting and start at the first poll after
  the file is fixed (or by hand, which answers 422 until then).
- New module `stage_models.py`: `STAGES`, `TIERS`, `read(settings)`, `write(settings,
  tiers)`, `slot_for(tier, asked)`, `stage_of(role)` (`shape`/`layouts` → `shape`,
  `builder:*` → `build`, `reviewer:*` → `review`, `learner` → `learn`, anything else →
  None, slot unchanged) and `tiered(provider, tiers) -> ModelProvider`.

### 3.3 How stages read it

- **Fixed at the run's start**, like the model server (ADR-004 10.4): every run-creating
  path that stores `model_server` (`Runner._create`, the follow-up and the request paths,
  the idea path through `Record.create_idea_run`) also stores `runs.stage_tiers` (JSON),
  **in both modes, but only when at least one stage is not `balanced`**; all `balanced`
  stores NULL. `Record.stage_tiers(run_id)` reads it; NULL means none.
- **Evaluations:** evaluation C's engine arm goes through `engine.start`
  (`Runner._create`), so it would read the setting. It does not see one: the
  evaluations' own data folders (`data_settings`) never copy `stage-models.json`, so the
  read gives all `balanced` and NULL is stored. A test runs an evaluation C engine-arm run
  with a non-balanced file in the main data folder and finds NULL and the base provider.
- `nodes._models(ctx, run_id)` returns `stage_models.tiered(base, tiers)` when the run has
  tiers, else the base provider itself (the same object: evaluations A, B, C, D and the
  recovery child make byte-for-byte the same calls). `tiered` maps `(role, slot)` to
  `(role, slot_for(tier, slot))` and calls the base provider. No stage code changes.
- A resumed run uses its stored tiers even if the setting changed since (hard rule 5:
  the finished steps are not repeated; the next ones use the run's own choice).
- **Scripted mode:** the setting is stored and applied the same way; the scripted
  provider then hands out `scripted-light` or `scripted-builder`, which is what the
  offline tests check. Scripted replies are keyed by role, so no script changes.
- **Hard rule 7 unchanged:** `tiered` only picks the slot; every call still goes through
  `models.invoke_model` / `invoke_structured` with its deadline and booking; an unknown
  cost is still booked as unknown and counted at the cap's worst case.
- **Evaluation E is not built.** The table of which tier wins where stays empty until it
  is.

### 3.4 API

- `GET /settings/stages` →
  `{"stages": {"shape": "balanced", "build": "balanced", "review": "balanced", "learn":
  "balanced"}, "models": {"shape": {"cheap": "…", "balanced": "…", "best": "…"}, "build":
  {…}, "review": {…}, "learn": {…}}, "source": "default" | "settings"}`. `models` is
  resolved from `current_model_server` in live mode and `scripted-light` /
  `scripted-builder` in scripted mode, so the screen shows what each choice means.
- `PUT /settings/stages` with exactly the four keys (pydantic, `extra="forbid"`, each a
  `Literal`), writes the file, answers like `GET`. 422 names the fields.
- `EngineApi.stage_models()` / `put_stage_models(body)`; the fake in `tests/fakes_api.py`.

### 3.5 Desktop

A section **"Model per stage"** on the Settings screen under the model server: four rows
(Shape, Build, Review, Learn), each a `SegmentedButton<String>` with cheap / balanced /
best (keys `tier-<stage>-<tier>`), under it the model each choice means ("cheap:
claude-haiku · balanced: claude-haiku · best: claude-opus"), a **Save** (key
`save-stages`) that sends all four, and the lines "Applies to runs started after saving."
and, under Build, "Build applies to the built-in builder only; an outside builder uses its
own model setup." (M11). A 422 shows the field names, as the server section does. An engine without the route
(404) hides the section.

## 4. L6: the trust number, shown only

### 4.1 Kind of app

The **build target** the plan chose (`plan.target`: `web-small` today, `flutter-android`
when the spec says Flutter), recorded from now on in `runs.target` (section 2.1). Runs
from before have no target: they form their own row, **"kind not recorded"**, and still
count (their two signals are recorded). Words: `web-small` "Small web apps",
`flutter-android` "Android apps (Flutter)", anything else as it is. (Assumption A3: the
library has no tags and the ideas' folders say what an idea is for, not what kind of app
it is.)

### 4.2 The two signals (ledger L6), from the record

Only answers a person gave count: `approvals.by` in `PERSON_BY = ("api", "cli")`;
`cli-auto` and anything else is left out (an unattended run always "picks" the first
layout).

1. **First layout picked:** runs with a `layout_picked` event whose spec approval
   (`approvals` row `kind='spec'`, `decision='approve'`) was a person's. `first` = those
   with `origin_rank == 1` (an adjusted pick keeps its origin rank and counts, as ADR-014
   section 7 counts it); `picked` = all of them. Runs offered no layouts (follow-ups,
   layouts off, a failed layouts stage) or approved without a pick are not counted.
2. **Accepted without correction:** runs whose **last** `kind='result'` approval row was
   a person's (a run whose last result answer was `cli-auto` is left out, even if a
   person answered earlier). `without` = decision `accept`; `answered` = `accept` + `correct`.

### 4.3 The number

`TRUST_MIN = 5`. Per kind: when `picked >= 5` and `answered >= 5`, `number` = the lower
of `first/picked` and `without/answered`, rounded to two places (assumption A2: both must
be high before a later switch could be offered). Otherwise `number` is null and the screen
says **"not enough runs"**, never a number.

`GET /trust` (module `trust.py`, pure over the record):

```json
{"min_runs": 5,
 "kinds": [{"kind": "web-small", "layout": {"first": 4, "picked": 5},
            "accepted": {"without": 7, "answered": 9}, "number": 0.78},
           {"kind": null, "layout": {"first": 1, "picked": 2},
            "accepted": {"without": 3, "answered": 4}, "number": null}]}
```

Kinds with no counted run are left out; `[]` when there are none. `EngineApi.trust()`;
the fake in `tests/fakes_api.py`.

### 4.4 Shown only

Nothing reads the number: `trust` is imported by `runner.py` (to serve it) and nothing
else in `src/app_factory`; no setting, state key or graph edge depends on it; every run
still stops at both approvals. **No switch that skips approvals** (ledger L6; the rules for
a later switch stay in the ledger).

### 4.5 Desktop

On the **Apps screen**, above the list, a small section "Trust, per kind of app" (key
`trust`), one line per kind:

- "Small web apps: 0.78 — first layout picked 4 of 5 · accepted without correction 7
  of 9";
- "Kind not recorded (earlier runs): not enough runs — 2 layout picks, 4 answered results
  (5 of each needed)".

Under it, in the secondary text colour: "Shown only. Every build still waits for your
approval of the spec and of the result." No switch, toggle or button in the section. With
no kinds: "No answered runs yet." An engine without the route (404) hides the section.

## 5. Screenshots: driving the real window

Every screen touched gets a screenshot of the **real desktop window against a real
scripted engine**, committed under `docs/screens/M14/` (PNG, at most 250 KB each). No
earlier milestone kept its screenshots in the repository; this folder starts the habit.

**Tools** (stdlib only; no computer-use tool, no `xdotool`, nothing installed):
`tools/xwd_png.py` (XWD to PNG, `zlib` + `struct`) and `tools/xtest_click.py` (`ctypes` on
`libXtst`: a click or typed text at a point relative to a window, its origin read from
`xwininfo -id`). Working originals exist from the planner's session
(`/tmp/claude-1000/s/978998896595/scratchpad/xwd2png.py` and `click.py`). M11 task 2 may
commit the same as `tools/xwd_png.py` and `tools/xclick.py` tonight: T2 reuses them if
they are on main when it starts, else adds them in its **first commit**.

**Engine:** its own port, never 8765 (Jan's engine may be running), and a fresh data
folder, scripted mode, never Jan's own data (hard rule 10):

    export FACTORY_DATA_DIR=$(mktemp -d)                 # FACTORY_MODE=scripted (the default)
    cd engine && uv run factory serve --port 8791 &      # token in $FACTORY_DATA_DIR/api-token

(`factory serve --port N` exists.) Runs are started and answered **through the API with
curl** on that port (`POST /runs`, `POST /runs/{id}/answer`), so the answers are recorded
with `by: api` and count for the trust number; `--auto-approve` answers as `cli-auto` and
would not. Enough for every screen: six delivered runs answered by a person (five picks of
layout 1, one of layout 2; five accepts, one correction), the correction's learned rule
approved with `POST /rules/{id}/decision`, and one run left waiting at the result
approval. For the trace with unknown costs, a second engine on another port and its own
fresh data folder with `FACTORY_SCENARIO=unknown-cost` (every call priced, no usage: cost
unknown), one run.

**Window:** `just desktop-build`, then start the bundle under XWayland at scale 1,
pointed at that engine, and keep its PID:

    GDK_BACKEND=x11 GDK_SCALE=1 FACTORY_API_URL=http://127.0.0.1:8791 \
      FACTORY_DATA_DIR=$FACTORY_DATA_DIR desktop/build/linux/x64/release/bundle/app_factory_desktop &
    PID=$!

**Pick the window by PID, never by title** (Jan's own App Factory window may be open):
the top-level window from `xwininfo -root -children` whose `xprop -id <win>
_NET_WM_PID` equals `$PID`. **Drive** it with `tools/xtest_click.py` (clicks and typing
relative to that window). **Save** each view with `xwd -id <win> -silent > /tmp/v.xwd`
and `python3 tools/xwd_png.py /tmp/v.xwd docs/screens/M14/<name>.png` (`xwd -root` fails
on this Wayland session; a single window works). **One builder takes screenshots at a
time:** the planner serialises T2's and T3's screenshot steps. Stop every process
started (engine, desktop) by PID when done.

## 6. What is not built

The phone's status line; any switch that skips an approval; evaluation E; a third model
per server; budgeting across subscriptions; a backfill of target and rules from old
checkpoints; arrows between rules; the "overridden often → back to the inbox" idea (ledger
"Raised, not decided"); a trace export; a CLI for the trace; LangSmith; changes to the
spec approval or the Runs tab.

## 7. Hard rules touched

- **1:** the trust number changes no approval (section 4.4; criterion E4).
- **5:** a resumed run keeps its stored tiers; `set_plan_facts` is idempotent.
- **6, 10:** the trace carries no text, argument or path; rule text and corrections are
  shown as plain data.
- **7:** every call still through the one entry point; unknown cost stays unknown in the
  record, the trace and on screen.
- **8:** cards only read; no status set, no finding changed.
- **9:** every new route is behind the token middleware (it is app-wide); no key passes.

No new guard, so no new switch-off plugin.

## 8. Work split (files apart) and sequencing

**Before any of them:** M11 task 2 is merged into main (it changes `api.py`,
`runner.py`, `types.py`?, `nodes.py`/`state.py` at the spec approval, `approve_spec.dart`,
`models.dart`). Each builder fast-forwards to local main first.

1. **T1 engine** (after M11 task 2): `record.py` (schema 8, four columns,
   `set_plan_facts`, `stage_tiers`, `model_calls` gains `at`/`error`, card and trust
   queries), `nodes.py` (`plan` calls `set_plan_facts`; `_models` wraps), `config.py`
   (`STAGE_MODELS_FILE`, `stage_models_path`, in `check_layout`'s list), new `trace.py`,
   `rule_cards.py`, `stage_models.py`, `trust.py`, `runner.py` (`trace`, `stage_models`,
   `put_stage_models`, `trust`, `rules`/`rule` add `card`, tiers stored at every run
   creation), `ideas.py` (auto-start refused once on a bad file), `types.py`
   (`EngineApi`, event type `autostart_refused`), `api.py` (four routes),
   `tests/fakes_api.py`,
   changed existing tests (schema version, `Record.model_calls` keys, route lists; the
   builder lists each), tests E1–E5. Must not touch the spec-approval code.
2. **T2 desktop: client layer and the Details door** (after M11 task 2; in parallel with
   T1, against sections 1.3, 2.2, 3.4, 4.3): **first commit, the client layer**:
   new `lib/engine/details_models.dart` (`RunTrace`, `TraceItem`, `RuleCard`,
   `StageModels`, `TrustView`), `models.dart` (only `Rule.card`, nullable),
   `engine_client.dart`, `http_engine_client.dart`, `test/fake_engine_client.dart`, test
   D4, and `tools/xwd_png.py` and `tools/xtest_click.py` unless M11's are on main
   (section 5). The planner merges that commit to main at once. Then: `run_view.dart`,
   new `run_details.dart`, new `trace_view.dart`, `run_progress.dart` (two type sets:
   "what happened" and the full log), `words.dart`, `approve_result.dart`,
   `app_view.dart`, tests D1–D3 and the changed existing tests (`run_view_test.dart`,
   `approve_result_test.dart`, `wireframe_test.dart`, `app_view_test.dart`,
   `precedents_test.dart`, `navigation_test.dart` as needed), screenshots S1–S5.
3. **T3 desktop: rule cards, Settings, trust** (after T2's client-layer commit is on
   main; in parallel with the rest of T2 and T1): `rulebook_screen.dart`, new
   `card_words.dart`, `settings_screen.dart`, `apps_screen.dart`, tests D5–D7 and the
   changed `rulebook_screen_test.dart`, `settings_screen_test.dart`,
   `apps_screen_test.dart`, screenshots S6–S9. Must not touch `words.dart`, and does not
   edit `test/fake_engine_client.dart` or the other client-layer files after T2's first
   commit (a gap there goes back to T2 through the planner).

Screenshots need T1 merged (the real engine's routes): T2 and T3 take them last, after
fast-forwarding to a main that holds T1, one at a time (section 5). The screenshot test
(S0) is committed with the last screenshot. **At milestone close** the planner looks at
every screenshot (no overflow or clipped text, "unknown" where a cost is unknown and never
"$0.00" for it) and says so in its report; that is a closing step, not a test. The README's description of the run view (if any) is updated by the
planner at close, since the README is being rewritten tonight by another task.

At most three builders here; with M11's still running, never more than four at once.

## 9. Assumptions for Jan

- **A1 "Applied in N apps"** means the rule was in force (in the plan's rules) for a build
  that was delivered, counted once per app. Alternative: only when the review cited it
  (it then counts the times the rule caught something, which is rarer and says less about
  breadth).
- **A2 The trust number** is the lower of the two shares, shown only when each has at
  least 5 person-answered runs. Alternatives: their mean; 10 runs.
- **A3 Kind of app** is the build target; runs from before M14 form a "kind not recorded"
  row and are not backfilled from their checkpoints (possible later: the plan is in each
  checkpoint). Alternative kinds: the idea's folder (personal, portfolio, throwaway).
- **A4 Three tiers on two models:** cheap = the light model, best = the builder model,
  balanced = today's choice per stage. A third model field per server is parked.
- **A5 The result approval keeps failing checks** on the main screen and folds the passing
  ones, the information-only check and the dropped-findings count into a closed "Details"
  section; the Runs tab stays as it is.
- **A6 An adjusted layout** counts as first-ranked when it came from the first layout
  (as ADR-014 section 7 counts it).

## Review (7 December, night; fresh read-only reviewer)

Fourteen points, all folded in. Blockers: the screenshot window is picked by the bundle's
`_NET_WM_PID`, never by title, and one builder takes screenshots at a time (1, section 5);
every scripted engine for screenshots runs on its own `--port`, never 8765, and the
desktop is pointed at it with `FACTORY_API_URL` (2, section 5). Should-fix: the method is
`GDK_BACKEND=x11 GDK_SCALE=1`, `xwd -id`, `tools/xwd_png.py` and `tools/xtest_click.py`,
no computer-use tool, reusing M11's copies if merged (3, sections 5 and 8); tiers are
stored only when one is not `balanced`, evaluation data folders never copy the file, and
an evaluation C run is tested to use the base provider (4, section 3.3); outside builders
(M11): the Build tier covers the built-in builder only, trace words for `outside` rows,
no tool rows for outside builds (5, sections 1.3, 1.4, 3.5); a bad stage file refuses
auto-starts once, recorded by one deduped event, not at every poll (6, section 3.2); the
result signal is "the last result approval was a person's" in both the ADR and E4 (7,
section 4.2); the screenshot test checks only existence, width and size, and the
planner's look moves to the milestone close (8, section 8). Nits: the totals example
reads "$0.12 + unknown"; E1's ordering and ties are tested from rows written directly
into the record; D7 looks for buttons only inside the trust section; PNGs at most 250 KB;
T3 does not edit the client-layer files after T2's first commit.
