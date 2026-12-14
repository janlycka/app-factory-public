# ADR-013: Apps with a life, follow-up runs, ideas typed on the desktop, features from the phone

- **Status:** accepted, 5 December evening, after a fresh read-only review (fifteen
  findings, all folded in; see "Review" at the end). Criteria:
  `docs/milestones/M7.criteria.md`.
- **Ledger:** L1 (apps, not runs), L2 (type an idea on the desktop), L3 (features
  dictated on the phone, queued as follow-up runs). `docs/03-ledger.md` wins over the
  brief; this ADR builds the smallest version of each "done when".
- **Extends:** ADR-002 (graph, record), ADR-005 (builder, workspace), ADR-007 (ideas
  intake), ADR-009 (criteria). Everything there holds unless changed here.
- **Assumptions for Jan:** questions 61–65.

## 0. What exists today (read 5 December)

- A run is the only unit. `Engine.start(idea, source=…)` (`runner.py:386`); `intake`
  creates `workspaces/<run_id>` (`nodes.py:228`); `deliver` runs `git init` if needed and
  commits only when the tree changed (`nodes.py:611`). The delivered commit lives only in
  checkpoint state (`runner.py:716`); checkpoints are a separate sqlite file
  (`runner.py:213`). Nothing ties two runs together; the only link is `ideas_in.run_id`.
- Run statuses: `running`, `waiting`, `interrupted`, `stopped`, `delivered`
  (`types.py:13`).
- `POST /runs` takes `{idea}` only (`api.py:242`). The desktop's only input is the
  "New run" dialog (`runs_screen.dart:304`).
- The builder lists a workspace's existing files and writes over them (`builder.py:576`)
  and refuses `.git` and dot-paths (`builder.py:236`). Shape and plan see only the idea
  and the rules.
- `Criterion` forbids extra keys (`criteria.py:96,117`); ids match `^c\d\d$`;
  `criteria.validate` numbers from `c01`; at most `FIXED_MAX` (20).
- The ideas poll reads only the `ideas` table of `ideas.db` (`ideas.py:206`), above a
  baseline fixed at the first poll (`ideas.py:671`). Idea to Repo also writes a `bugs`
  table: `id, idea_id, title, description, reported_on, status ('open'|'synced'|'fixed'),
  kind ('bug'|'feature', default 'bug')`, linked to an app only by `idea_id`.
- Record schema 6.

## 1. The app

An **app** is one workspace with a history of runs.

- **Schema 7** (all tables of this ADR, created by E1; `_add_column` for columns):
  - `apps`: `id TEXT PK` (`a-YYYYMMDD-<6 hex>`, chosen like run ids), `title TEXT NOT
    NULL`, `created_at`, `updated_at`, `workspace TEXT NOT NULL` (the folder's name under
    `workspaces/`), `origin TEXT` (JSON, the same shape as `runs.source`: null for typed,
    `{"kind":"phone","idea_id","title"}` for the phone).
  - `runs` gains `app_id TEXT`, `kind TEXT` (`new` | `feature` | `fix`), `request TEXT`
    (null for `new`) and `commit_sha TEXT` (the delivered commit, written by
    `Engine._after` on delivery).
  - `requests_in` (section 4) and `request_sources` (its baseline per source).
- **A new idea creates its app at start**, in the same record transaction as the run
  (typed: `create_run`; phone: `create_idea_run`), with the run's id as the workspace
  folder name (so `workspaces/<run_id>` stays as today). Title: the idea's first 60
  characters at start; the runner sets it to the spec's title when a **`new`** run's
  spec interrupt is reached. Follow-ups never rename the app. `updated_at` moves with
  every run event of the app.
- **Old runs:** `record.migrate` gives every existing run its own app (title = idea's
  first 60 characters, workspace = run id, `kind = new`, `commit_sha` null). Then, once,
  best-effort, `Engine.__init__` fills title and `commit_sha` from each old delivered
  run's checkpoint. An app whose latest delivered run has no `commit_sha` refuses
  follow-ups with the reason `"no delivered commit recorded"`.
- **State** is derived, never stored: `building` when one of its runs is `running`,
  `waiting` or `interrupted` (an interrupted run blocks its app until resumed); else
  `delivered` when any run of the app was delivered; else `stopped`. Its **head** is the
  `commit_sha` of its latest delivered run. A stopped follow-up does not change a
  delivered app's state.

## 2. The follow-up run (L1)

`Engine.start_follow_up(app_id, request, kind, *, source)`:

- **Refused** with 409 and nothing created, in one record transaction that checks and
  inserts (so two parallel requests cannot both start), with these reasons:
  `"app is busy"`, `"app has no delivered run"`, `"no delivered commit recorded"`,
  `"kind must be feature or fix"`, `"request is empty"`, `"request is longer than 4000
  characters"`. An unknown app is 404. One run at a time per app; a request that arrives
  while one runs is queued (section 4), never injected into the running build.
- **The runs row:** `idea` = the request (the column is NOT NULL), `app_id`, `kind`,
  `request`, `source`. **The first input** (frozen at creation, so a resume never
  recomputes it; hard rule 5) carries `workspace` (the app's folder), `app_spec` (the
  last delivered spec's title and text) and `carried` (the carried criteria, below).
  `intake` uses that workspace and creates none. Recovery of a run that died before its
  first checkpoint covers follow-ups too (`open_idea_runs` and `recover_idea_run` extend
  to `runs.kind != 'new'`), and the engine recovers such follow-ups at its start
  (`Engine.recover_follow_ups`) whatever the ideas source, so a typed follow-up never
  blocks its app for good.
- **Workspace check:** before `shape`, `intake` checks, with `GIT_SAFE`, that the
  workspace's HEAD is the app's head and `git status --porcelain` is empty; otherwise the
  run stops with `stop_reason "workspace changed outside the factory"` and nothing in the
  folder changes.
- **A stopped follow-up leaves the tree at head:** when a follow-up stops after `build`
  touched the folder (cap, guard, rejection), the runner runs `git stash push -u -m "App
  Factory run <run_id> stopped"` (with `GIT_SAFE`), so nothing is lost and the next
  follow-up starts clean. The stash is named in the run's stop event. "Build touched the
  folder" means the record holds a `build` stage row that got past its cap check; a run
  stopped before that (a rejected spec) leaves the folder as it is, hand edits included.
- **Shape sees the app:** `shape_messages` and `shape_reply` gain a keyword-only `app:
  tuple[str, str] | None = None` (title, text). With `app`, the human message holds
  three data blocks (hard rule 6): `<app>`, `<request>` (in place of `<idea>`) and the
  rules, and the system prompt is `prompts.SHAPE + "\n\n" + prompts.SHAPE_CHANGE`, a new
  constant: "This is a change to an existing app. Write the spec of the change only; say
  what stays as it is only where the change touches it." `prompts.SHAPE` and the
  messages without `app` stay byte for byte as today, so evaluation A's `prompt_hash`
  for its frozen set does not move (P4 asserts it).
- **Carried criteria:** the follow-up's `spec.criteria` start with the criteria of the
  app's last delivered run **that passed its final checks**, with their ids unchanged;
  their ids are listed in `spec.carried_ids` (no new key inside a criterion). The new
  spec's own criteria are numbered from the highest carried id plus one. Above
  `FIXED_MAX` in total, the new ones past the cap are dropped with the reason
  `"over the limit of 20 criteria"`. The spec approval shows the two groups; the person
  may drop a carried criterion there like any other. The done check and the checks stage
  read `spec.criteria` as today.
- **Both approvals, own caps:** the spec approval and the result approval are the run's
  own (hard rule 1); caps are per run as today. **Publishing** a run hands over the
  app's folder only while it is exactly at that run's delivered commit (HEAD is the
  commit and the tree is clean); otherwise it is refused, so an earlier run's approval
  never covers a later follow-up's commit or a hand edit.
- **Deliver** commits on top of the app's head with the message `App Factory run
  <run_id> (<kind>): <request>`, where the request has control characters removed,
  whitespace collapsed and is cut to 60 characters (hard rule 6: the text is data).
  Deliver commits only while HEAD is the app's head; when HEAD is already the run's own
  commit (message starting `App Factory run <run_id>`) and the tree is clean, a resumed
  deliver keeps it; any other HEAD stops the run with "workspace changed outside the
  factory".
- **Builders and `.git`:** for the first time a builder works in a folder holding `.git`.
  Every builder must keep refusing `.git` and dot-paths (`builder.py:236`); a test pins
  it for a follow-up's workspace.

## 3. On the desktop (L1 and L2)

- **Apps is the first rail entry** and the start screen. Runs stays as the second entry,
  unchanged. The connection actions and connection errors that `home_shell.dart` passes
  to `RunsScreen` today go to the Apps screen too.
- **Apps list:** one row per app, newest `updated_at` first: title, state, number of
  runs, "N waiting" when requests are queued, last run's cost.
- **New idea (L2):** a plain multi-line text field at the top of the Apps screen with an
  "Add idea" button, calling `POST /runs`. Not a chatbot: no model call happens before
  the run. A typed idea is recorded as today (`runs.source` null, `run_started` event);
  that is "recorded like one from the phone" for L2.
- **App page:** title, state, head commit (short), the history of its runs (newest
  first: kind, request or idea, status, cost, date; tap opens the run view), the waiting
  requests with a **Start** button each, and a text field "Ask for a feature or a fix"
  with **Feature** and **Fix** buttons, enabled only when the state is `delivered`. A 409
  shows its reason.
- **Spec approval:** the carried criteria are shown as their own group, "Kept from
  earlier runs", above the new ones.

## 4. Features and bugs from the phone (L3)

- **The poll reads `bugs`** from the same `ideas.db` snapshot when the table and its
  `id, idea_id, title, status` columns exist (missing: nothing read, no error; missing
  `kind`: `bug`; missing `description` or `reported_on`: empty; a `bugs` table that
  cannot be read becomes the poll's error note, `bugs: …`, and the ideas are still
  read). A **baseline** per
  source is fixed at the first poll that sees the table (`max(bugs.id)`), as for ideas;
  only rows above it are taken. A row is taken when `status` is `open` or `synced`,
  `kind` is `feature` or `bug`, and its `idea_id` (after `normalise_id`) belongs to an
  idea whose run belongs to an app. Other rows are ignored.
- **`requests_in`:** `id INTEGER PK`, `source, bug_id, idea_id, app_id, kind (feature |
  fix), text` (title, a blank line, description; cut to 4 000 characters as a whole),
  `title` (cut to 200), `reported_on, pulled_at, run_id, started_by, started_at`, unique
  on `(source, bug_id)`, `INSERT OR IGNORE`. A bug becomes `fix`. The text is data: it is
  shown and becomes a follow-up's `request`, nothing else.
- **Queued, not injected:** a pulled request waits on its app. It starts as a follow-up
  (request = `text`) when the person presses **Start** on the app page, or by itself when
  ideas auto-start is on and the app is idle. **This reads L3's "with autopilot (L6) it
  may start by itself" as the existing ideas auto-start switch** (question 64). The
  daily auto-start cap counts `started_by = 'auto'` in `ideas_in` and `requests_in`
  together, checked in the same transaction as the insert. The spec approval stops it
  either way.
- The engine still only reads the ideas repository; it never writes `bugs.status`. (ADR-033,
  M56: the one write since is marking a delivered idea `done` with its icon, after its own
  approval.)

## 5. API

- `GET /apps` → `[{app_id, title, state, runs, waiting, last_cost_usd, unknown_calls,
  updated_at}]`.
- `GET /apps/{id}` → `{app_id, title, state, head, runs: [RunSummary], waiting:
  [{request_id, kind, title, reported_on}]}`; 404 when unknown.
- `POST /apps/{id}/runs` `{request, kind}` → 202 `{run_id}`; 409 `{detail: <reason>}`
  with the section 2 reasons.
- `POST /apps/{id}/requests/{request_id}/start` → 202 `{run_id}`; 409 with a reason (the
  section 2 reasons, or `"request already started"`); 404 when unknown.
- `POST /runs` is unchanged (`{idea}`); it now also creates the app. `RunSummary` gains
  `app_id` and `kind`.
- All new routes need the token and answer only on 127.0.0.1 (hard rule 9), as today.
  `api._KNOWN_FIELDS` gains `request`, `kind`, `app_id`, `request_id`.
- **SSE:** `app_changed` is a new `EventType`, sent with the sentinel run id `"apps"`
  (like `IDEAS_RUN_ID`) and `data {app_id}` whenever an app's runs or requests change.

## 6. What is not built

Renaming or deleting an app; merging apps; a follow-up on an app never delivered (start
a new idea instead); editing a request; writing status back to the phone; injecting a
request into a running build; applying a stash; the wireframe (L4); the library (L5);
the trust number (L6).

## 7. Work split (files do not overlap at the same time)

1. **E1 engine core** (builder 1): `record.py` (schema 7, every table and column above,
   the busy check and insert, the migration), `runner.py` (`start` creates the app,
   `start_follow_up`, title, `commit_sha`, the stash on stop, the backfill, recovery),
   `nodes.py` (intake's workspace and check, shape's `app`, carried criteria, deliver
   message), `prompts.py` (`SHAPE_CHANGE`), `api.py` (section 5 routes except the request
   start; `waiting` is an empty list until E2), `types.py` (`EngineApi`, `RunSummary`,
   `EventType`), `state.py`, `errors.py` (not found 404, refused 409), the API tests' fake
   engine. Tests P1–P6.
2. **D1 desktop** (builder 2, in parallel, against section 5 and the fake client):
   `models.dart`, `engine_client.dart`, `http_engine_client.dart`, `home_shell.dart`,
   `main.dart`, `approve_spec.dart`, new `apps_screen.dart` and `app_view.dart`, tests in
   `desktop/test/` (`navigation_test.dart` updated: Apps at start). Test D1.
3. **E2 phone requests** (builder 3, **after E1 merges**, so its edits to `record.py`,
   `runner.py` and `api.py` follow E1's): `ideas.py` (read `bugs`), methods on `record.py`
   for `requests_in` and the shared cap, `runner.py` (the `EngineHooks` method for
   auto-start), `api.py` (the request start route, `waiting` filled). Tests P7–P8.

## Review (5 December, fresh read-only reviewer)

Fifteen findings, all folded in: carried criteria kept in `spec.criteria` with ids
unchanged, marked by `spec.carried_ids`, only those that passed, capped at `FIXED_MAX`
(1); a stopped follow-up is stashed and a delivered app stays delivered (2); `commit_sha`
on runs, migration without checkpoints plus a best-effort backfill (3); the follow-up's
runs row, frozen first input and recovery (4); busy defined, check and insert in one
transaction (5); `SHAPE_CHANGE` and a keyword-only `app`, evaluation A's hash pinned (6);
exact API shapes, `requests_in.id`, `app_changed` with a sentinel run id (7); missing
engine files in the split (8) and desktop files (9); a baseline for `bugs`,
`normalise_id`, the 4 000-character cut on the whole text (10); the shared daily cap
(11); title written only by a `new` run's spec, one `origin` shape (12); the deliver
message cleaned (13); L3's autopilot reading and L2's "recorded like" stated (14);
builders keep refusing `.git`, intake's git uses `GIT_SAFE` (15).
