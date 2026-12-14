# ADR-023: An easy view and a full view, and a setup checklist (L13)

- **Status:** accepted, 9 December 2026 (night), after review (13 findings folded in). Criteria: `docs/milestones/M20.criteria.md`.
- **Ledger:** L13: "one interface with two levels. The easy view is the default and shows
  nothing a newcomer would not understand. One switch reveals the rest. This extends L7;
  it is not a second interface." And: "a first screen with one line and a tick per step:
  a model answers; the ideas repository can be read; the tokens work; the browser check
  runs; the phone has sent an idea; an outside builder was found (optional). Each failed
  step says what to do." Done when "a clean install shows the checklist, and every tick
  turns green by following only what the screen says."
- **Builds on:** ADR-004 (settings, the local API), ADR-007 (the ideas repository),
  ADR-017 (outside builders), ADR-018 (the screens, the Details door), ADR-019
  (`ready.json`), L7 (decisions and exceptions on the main screens).

## 1. The setup checklist

**The engine answers it:** `GET /setup` returns the items in a fixed order, each with
`id`, `ok` (true, false, or null for "not known yet"), `optional`, a one-line `label`,
and, when not ok, `todo`: one fixed sentence saying what to do (commands go here), and
`where`: the desktop screen to open (`settings-model`) or null. No item ever carries a
key, a token or a URL with a token.

| id | label | ok when | todo when not |
| --- | --- | --- | --- |
| `model` | A model answers | the newest `model_calls` row with `run_id = 'settings-test'` (the existing `POST /settings/models/test` books one) has outcome ok; null before any test | scripted mode: "Add FACTORY_MODE=live to .env and restart the engine." Settings refused (no key): "Open Settings, choose your model server, enter its key in .env, and press Check." Failed call: "Open Settings, check the model server and press Check." `where`: `settings-model`. |
| `ideas` | The ideas repository can be read | ideas are on and the last poll's `last_error` is empty | off: "Add FACTORY_IDEAS_REPO and GITHUB_TOKEN to .env and restart the engine." error: "The last check of the ideas repository failed (<status>). Check the repository name and that the token can read it." `where`: null. |
| `token` | The GitHub token works | the last poll's `last_error` does not start with `401`, nor with `403` unless it says rate limited; null when ideas are off, the source is a folder (`FACTORY_IDEAS_DIR`), or before the first poll | "Make a fine-grained token with Contents: read for the ideas repository and put it in .env as GITHUB_TOKEN." (A 404 for a private repository the token cannot see shows on `ideas`, not here.) |
| `browser` | The browser check runs | the browser probe's last outcome | "Run: cd engine && uv run playwright install chromium, then press Refresh." |
| `phone` | The phone has sent an idea | any `ideas_in` row for the source, pulled or skipped | "Install App Factory's phone app, set it up with the same repository, and send a new idea after the ideas row is green." |
| `outside` (optional) | An outside builder was found | `outside_builder.find` finds one (PATH or its known place; no program is run) | "Optional: install Claude Code or OpenCode to build with it." (the outside builders `outside_builder.OUTSIDE` knows) |
| `flutter` (optional) | Phone apps can be built | `flutter_env.ready(settings) == []`, from the cached probe | "Optional: run factory flutter setup (about 15 minutes, needs the network once)." |

- `GET /setup` makes **no model call and no paid call**, and runs no program itself. The
  model row reads the record; the desktop's Check on that row calls the existing test
  route (one tiny call to the light model, as today, with its 10-second spacing).
- **The probes** (browser, flutter) run in the background, never inside a request:
  - The browser probe runs `python -P -m` like `WebChecker`, with `config.child_env()`
    (no key), in its own session, and the process group is killed at 30 s (a hang is
    false).
  - The flutter probe is `flutter_env.ready`.
  - Both start at engine start. `GET /setup` starts them again when their last outcome is
    false and at least 30 s have passed, never two at once. Until a first outcome they
    are null.
- The checklist is **complete** when every item that is not optional is `ok: true`; null
  counts as not complete.
- *As built (M20 review):* an item that is null or ok carries no `todo` and no `where`;
  the desktop shows the model row's Check button whatever its state. `ideas` is null
  before the first poll. The ideas todo quotes the stored `last_error` (a status code and
  fixed words, never a body or the token), cut to 80 characters. A settings refusal for the
  model row is worked out without a call (`config.key_present`). The 30 s spacing counts
  from the end of the last probe. The probes are stopped with the engine, and tests use
  inert probes unless they test the real one.
- *M19/M20 close-out:* a `token` row that does not apply (a folder source, or ideas off)
  is optional and null, shown as "Not needed", and left out of `complete`. The token and
  ideas todos end with "Then restart the engine." (the token is read at engine start).
  `GET /setup` starts a due probe before it answers and reports a running probe as null;
  a false outcome is probed again after 5 s, and the desktop reads `/setup` again every
  3 s while a probe row is null, up to a minute. The desktop decides whether to open on
  the checklist on the first successful load of the session, also when the engine came up
  after the desktop. The `flutter` row carries a `note` when real-phone installs still
  need the arm64 warm-up. Tests that start `factory serve` switch the probes off in the
  child (`FACTORY_SETUP_PROBES=off`), which stops only the two probes.

**The desktop shows it:**

- **On a clean install the checklist is the first screen.** Clean means: no app in the
  record and the checklist not complete. An engine without `/setup` (404) opens on Apps.
- It shows one row per item: a tick, a cross or a dash, the label, and under a failed row
  its `todo` and, when `where` is set, a button to that screen. Refresh reads `GET
  /setup` again. "Continue to App Factory" is always there; the checklist blocks nothing.
- It stays reachable from Settings ("Setup checklist") at any time.
- Once complete, it is not shown at start again (the clean-install rule), with no stored
  flag.

## 2. The easy view and the full view

- **The easy view is the default.** One switch in Settings, "Show everything (the full
  view)", turns on the full view. It is kept in the desktop's own preferences file,
  `$XDG_CONFIG_HOME/app-factory/desktop.json` (else `~/.config/app-factory/desktop.json`),
  written with `dart:io`, no new package. The path can be set for tests.
- **The level reaches the screens through one inherited widget,** `ViewLevel`. With no
  `ViewLevel` above it, a screen shows the full view. The app root supplies the stored
  level, easy by default. So existing tests that pump one screen are unchanged.
- **The easy view hides** what a newcomer would not understand (L7: mechanics):
  - the **Runs** item of the navigation. The phone ideas' status line, "Check now" and
    Start move to a widget on **Apps**, shown in both views. Runs remain reachable from
    each app's page; every run belongs to an app from its start;
  - the **Details** door on the run view and on the result approval (the Stages tab, the
    sequence diagram, the trace);
  - **Model per stage** and the engine **Mode** section in Settings;
  - the result approval's folded "Details" (checks that passed, timings, restores).
- **The easy view keeps** every decision and exception: Apps (with the phone ideas),
  Inbox, Rulebook, Settings (model server, image model, the checklist, the switch), the
  approvals with Accept and Correct, why a run stopped, what it cost, what was assumed,
  and "Try it on a device".
- The full view is today's interface, unchanged except that the phone ideas also show on
  Apps.
- One interface: every screen is the same widget in both views; the view only removes
  parts. No screen exists only in the full view except the Runs list.

## 3. Hard rules

- 9: `GET /setup` answers only with the token, on 127.0.0.1, and never carries a key or
  token. The browser probe runs with `config.child_env()`, as the browser checks do.
- 7: the only model call is the existing test, unchanged.

## 4. Not included

Installing anything for the user; a checklist on the phone; a third level of view; a
guided tour.

## Assumptions for Jan

- **D1.** Two optional items besides the ledger's six: Flutter setup (phone apps). The
  outside builder stays optional as the ledger says. *Alternative:* the ledger's six only.
- **D2.** The checklist never blocks: "Continue to App Factory" is always there.
  *Alternative:* block until the required items are green.
- **D3.** The easy view hides the Runs list, the Details door, Model per stage, Mode and
  the result approval's Details. *Alternative:* hide less (only the trace and Model per
  stage).
- **D4.** The model row reflects the last connection test and checks only when you press
  Check (one tiny call). *Alternative:* test at every start.
- **D5.** The phone ideas (status, Check now, Start) move to Apps, in both views.
  *Alternative:* keep them on Runs and show Runs in the easy view.
