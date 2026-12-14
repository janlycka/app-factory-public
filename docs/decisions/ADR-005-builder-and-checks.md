# ADR-005: The built-in builder, the `web-small` checks and the live stages

- **Status:** accepted after review (section 10 is binding and wins over sections 1–9)
- **Date:** 2026-12-04
- **Milestone:** M2 (rest): "It builds one small web tool within its caps; the checks open
  it in a headless browser; every call is recorded with cost"
- **Inputs:** brief sections 3, 5, 8 (rules 2, 3, 6, 7, 9), 11; ADR-002, ADR-003, ADR-004;
  Jan, 4 December: Playwright approved; his model server is a $0 local proxy
  (`claude-opus` builder, `claude-haiku` light)

The graph does not change. What changes: a real builder plug, a real checker, live
prompts for shape, review and learn, the reviewer sees a screenshot, and which plugs run
is chosen by the mode.

## 1. Modules and owners

| File | What | Task |
| --- | --- | --- |
| `check_names.py` (new, planner, committed first) | `CHECK_NAMES = ("index-exists", "page-opens", "console-clean", "no-external-requests", "has-content")` — the fixed list (hard rule 3) | planner |
| `builder.py` (new) | `BuiltinBuilder`, its four tools, the tool loop, `require_known_check` (rule 3 guard) | A |
| `webcheck.py` (new) | the browser check as a subprocess entry point (`python -m app_factory.webcheck`) | B |
| `checks_web.py` (new) | `WebChecker` (runs `webcheck` in a subprocess), `CheckRequest`, artifacts folder | B |
| `plugs.py`, `nodes.py` (`checks` only), `scripted.py`/`ScriptedChecker` | `Checker.check(req: CheckRequest)` | B |
| `prompts.py` (new) | the live prompts (shape, builder, reviewer, learner) | C |
| `plugs.py` (reviewer, learner, `live_plugs`), `nodes.py` (`shape`, `build`, `review`), `scenarios.py`, `runner.py` (plug choice), `rulebook.py` (`reviewable` with screenshots) | wiring | C (after A and B merge) |

`engine/pyproject.toml`: `playwright` added by the planner (done); Chromium is installed
per machine with `uv run playwright install chromium` (README, `just setup`).

## 2. The built-in builder (`builder.py`, task A)

A hand-written LangChain tool loop, not a nested LangGraph agent (no checkpointer
question; lesson "a nested agent inherits the checkpointer" does not arise). Every model
call goes through `models.invoke_model` (rule 7), so the deadline, the budget check and the
booking happen per step.

```python
class BuiltinBuilder:
    def build(self, req: BuildRequest) -> dict   # status done|limit|failed, summary, assumptions, files
```

- `BuildRequest` gains `run_check: Callable[[str], dict]` (the node passes a closure that
  runs the checker on this workspace; task C wires it; A tests with a fake).
- **Messages:** a system prompt (`prompts.BUILDER_SYSTEM`, a parameter of the class so A can
  test before C writes prompts.py: A uses a short placeholder) and one human message with
  data blocks: `<spec>`, `<standards>`, `<findings>` (round > 0: rule id, what, reason) —
  each block's text escaped so a `</spec>` inside the data cannot close it.
- **Loop:** step `s = 1..req.max_builder_calls`: role `builder:r<round>:s<s>`, slot
  `builder`, model bound with the four tools (`bind_tools`, `parallel_tool_calls` not
  forced). If the reply has tool calls, run them in order, append the reply and one
  `ToolMessage` per call, continue. If it has none, the builder is done: `summary` = the
  reply text (first 2000 characters), `assumptions` = the lines after a line
  `Assumptions:` that start with `- ` (at most 10, each at most 200 characters).
  Reaching the step limit: `status: "limit"` with the summary so far. A model-call
  exception propagates (the stage's retry and caps handle it).
- **Tools** (names and argument names are binding; each returns a short text result; a
  refused call is a result, never an exception, and its text names the field and the
  reason, never echoes the rejected value):
  - `list_files(path: str = ".")` — files and folders under `path` (relative), at most 500
    entries, `.git` hidden.
  - `read_file(path: str)` — at most 50 000 characters (cut with a note).
  - `write_file(path: str, content: str)` — content at most 200 000 characters; at most
    50 files and 2 MB in the workspace; parent folders created; extensions `.html .htm
    .css .js .mjs .json .svg .md .txt` only; never under `.git/`, never named `CLAUDE.md`,
    `AGENTS.md` (case-insensitive; hard rule 6's spirit: no file that instructs an agent).
  - `run_check(name: str)` — `require_known_check(name)` (hard rule 3) then
    `req.run_check(name)`; returns `passed` and the item's detail.
  - Every path goes through `plugs.contained_path` (hard rule 2; resolve symlinks, inside
    the workspace, never the workspace root itself for writes).
- Each tool call appends a `tool_call` event (`{"tool", "outcome": "ok"|"refused"|"error",
  "duration_ms"}`, no path, no content; new event type) through a callback in
  `BuildRequest` (`on_tool: Callable[[str, str, int], None]`, default no-op; C wires it).
- **Switch-offs:** `off_rule2_contained` patches `plugs.contained_path` to a plain join →
  `test_rule2_workspace.py` red (write `../x`, write through a symlink pointing out, read
  `/etc/hostname`-style absolute paths, all through the tool loop with scripted replies);
  `off_rule3_checks` patches `builder.require_known_check` to accept any name and makes
  `run_check` run the name as a shell command (simulating "a tool that takes a command
  line") → `test_rule3_checks.py` red (a scripted `run_check("touch pwned")` creates no
  file and is refused; every name outside `CHECK_NAMES` is refused).
- Scripted tests use `scripted.call/calls` replies keyed `builder:r0:s1`, `…:s2`, ….

## 3. The `web-small` checks (`checks_web.py`, `webcheck.py`, task B)

```python
@dataclass(frozen=True)
class CheckRequest:
    run_id: str
    workspace: Path
    round: int
    artifacts: Path          # <data>/artifacts/<run_id>, created by the node
    only: str | None = None  # one name of CHECK_NAMES (the builder's run_check), else all

class Checker(Protocol):
    def check(self, req: CheckRequest) -> dict   # passed, items [name, passed, detail], screenshot
```

- `WebChecker` runs `python -m app_factory.webcheck <workspace> <artifacts> <round>
  [<only>]` with `config.child_env()` (rule 9), cwd = workspace, a 60 s timeout (killed
  after; the result is then `page-opens` failed, detail `"timeout"`), and reads one JSON
  object from its stdout. Paths are passed as arguments, never through a shell.
- `webcheck` opens `index.html` with Playwright's headless Chromium at 1280×800, via
  `file://`; **every request whose URL is not a `file://` URL inside the workspace is
  aborted** (no network for a built page) and counted. Items, in `CHECK_NAMES` order:
  `index-exists`; `page-opens` (the `load` event within 10 s); `console-clean` (no console
  `error` and no uncaught page error; detail = count); `no-external-requests` (detail =
  count); `has-content` (visible text in `body` after load, at least 1 character).
  A full-page screenshot, clipped to 1280×2400, is written to
  `<artifacts>/screenshot-r<round>.png`; `screenshot` in the result is that path relative
  to the data folder, or null. Details are counts or fixed words, never page text.
- `checks` node: builds the `CheckRequest`, stores the result in `state.checks`. The
  artifacts folder lies under the data folder, outside every workspace (so `deliver`
  never commits a screenshot); `check_layout` refuses an artifacts folder inside the
  workspaces folder.
- `ScriptedChecker` takes a `CheckRequest` too (behaviour unchanged, no screenshot).
- Tests run real Chromium on local files (offline); they are marked `browser` and skipped
  with a clear reason when Chromium is not installed.

## 4. Live stages and plug choice (task C)

- `runner` chooses plugs by mode: scripted → the scenario's plugs (as now); live →
  `plugs.live_plugs()`: `BuiltinBuilder(prompts.BUILDER_SYSTEM)`, `WebChecker()`,
  `LiveReviewer()`, `LiveLearner()`, `FakePublisher()` (publishing stays out of M2).
- New scenario `builtin` (scripted): `BuiltinBuilder` + `WebChecker` with scripted
  tool-call replies that write a real `index.html` with a heading; the reviewer finds
  nothing → delivered. Proves the whole live wiring offline.
- `shape` uses `prompts.SHAPE` (said / implied / gaps, a short spec of what to build as a
  single-page web tool, at most three questions only where a wrong guess is expensive);
  the idea goes in an escaped `<idea>` block marked as data.
- `LiveReviewer`: one structured call per round (`reviewer:r<n>`, slot `light`,
  `ReviewReply`); the prompt holds the rule block (`rulebook.reviewable(rules,
  screenshot=…)`: `diff`/`both` always, `screenshot` too when a screenshot exists), the
  spec, the workspace's text files (contained, at most 60 000 characters in all, in an
  escaped `<files>` block) and the checks summary; with a screenshot, one image content
  part (`data:image/png;base64,…`). `keep_cited` is called with the same `screenshot` flag.
  It is told: cite only these rule ids; an empty list is a good answer.
- `LiveLearner`: `RuleDraft` from the correction, the user's reason and the spec, with the
  scope list in the prompt.
- `build` passes `run_check` (a closure calling the checker with `only=name` and the
  run's artifacts folder) and `on_tool` (appends `tool_call` events).

## 5. Rules in this part

| Rule | Guard | Switch-off and test |
| --- | --- | --- |
| 2 | `plugs.contained_path` in every builder tool | `off_rule2_contained` → `test_rule2_workspace.py` |
| 3 | `builder.require_known_check` against `check_names.CHECK_NAMES` | `off_rule3_checks` → `test_rule3_checks.py` |
| 6 | data blocks escaped; the builder cannot touch caps, rules or prompts (it has only four tools) | `test_m2_b6_injection.py` (no switch-off: no single guard) |
| 9 | `child_env()` for the check subprocess | existing `off_rule9_env` target gains a test |

`test_switch_off.py` requires thirteen plugins.

## 6. Worst case and caps

`max_builder_calls` (20) already bounds the builder's model calls per attempt; ADR-002
section 11's numbers stand (195 / 800). Each `run_check` is code, not a model call.

## 7. The live smoke (planner, after C)

One live run on Jan's local server (cost $0): an idea typed into `factory run`, the spec
approved, the built-in builder builds, checks open it, review with the screenshot, result
approved. Written up in `docs/spikes/M2-live-smoke.md` with the run id, the number of model
calls per stage, durations, the screenshot and what went wrong.

## 8. Not in M2

The per-call ledger (a killed build stage repeats its paid calls; rule 5 holds per stage;
with a $0 server this costs nothing): later, before E2/E3 on OpenRouter. `ask` and
`standard_for` builder tools (M3 rest). The external builder. Publishing.

## 9. Readings taken (also in `docs/questions-for-jan.md`)

28. The built page gets no network at all in the checks (every non-workspace request is
    blocked and counted). *Alternative:* allow CDNs.
29. The builder may write only web files (`.html .css .js .json .svg .md .txt`), at most
    50 files and 2 MB.
30. Assumptions are read from an `Assumptions:` list at the end of the builder's final
    message.

## 10. Review (fresh reader, 4 December): resolutions — binding

1. **No network, for real.** `webcheck` uses `browser.new_context(offline=True,
   service_workers="block", accept_downloads=False)`, `context.route` (not `page.route`)
   for every request, popups closed on open, and launches Chromium with
   `--force-webrtc-ip-handling-policy=disable_non_proxied_udp`. B5 gains tests: a page
   opening a WebSocket to a test listener on 127.0.0.1 (the listener sees nothing), a
   `fetch` to 127.0.0.1, `window.open`.
2. **Files are served, never followed.** Every `file://` request: unquote the path,
   resolve it, require it inside the resolved workspace through `plugs.contained_path`
   (called through the module), then `route.fulfill(path=resolved)`; anything else is
   aborted and counted. B5 gains a symlink-in-the-workspace case (`<iframe src=link.txt>`
   to a file outside): its text appears neither in the page nor in the screenshot.
3. **Chromium runs without its sandbox on this machine** (AppArmor blocks user namespaces;
   `chromium_sandbox=True` fails with "No usable sandbox"). Accepted risk, recorded as
   question 31: model-written JavaScript runs in an unsandboxed renderer, inside a
   subprocess with `child_env()`, offline, with workspace-only file access (items 1, 2).
   *Alternative:* an AppArmor profile for Playwright's Chromium.
4. **`list_files(".")` works:** reading tools may name the workspace root (a
   `contained_path(..., allow_root=True)` variant, or the tool special-cases `"."`); writes
   never may. Tested.
5. **`off_rule3_checks` runs nothing.** Under the plugin `require_known_check` accepts any
   name; the target test asserts the fake `run_check` was never called with an unknown
   name and that the tool result says refused. No shell, no file. (Section 2's "run the
   name as a shell command" is withdrawn.)
6. **Switch-off targets hold only tests the plugin breaks,** with no skip and no browser:
   `test_rule2_workspace.py` uses names that pass every other check (`../x.html`, a
   symlinked folder, an absolute `/tmp/…/x.html`); positive tests live elsewhere. The new
   rule 9 test fakes `subprocess.run` and asserts the env has no secret. Guards are looked
   up at call time through their module: `plugs.contained_path`,
   `builder.require_known_check`, `config.child_env` — never bound into a `@tool`
   closure, an import by name or a default argument.
7. **Task split.** The planner commits first (done with this section): `tool_call` in
   `EVENT_TYPES` (and ADR-002 section 5's closed set), `BuildRequest.run_check` and
   `.on_tool` with defaults, `CheckRequest` and the new `Checker.check(req)` in `plugs.py`,
   `ScriptedChecker` and `nodes.checks` updated, `Settings.artifacts_dir` and its
   `check_layout` refusal, the `browser` marker. Task A then owns only `builder.py` and its
   tests and switch-offs; task B only `webcheck.py`, `checks_web.py` and their tests; the
   planner updates `test_switch_off.py`'s required set at merge.
8. **Malformed tool calls** (`invalid_tool_calls`, unknown tool names) get a "refused"
   `ToolMessage` naming the reason, and the loop continues; only a reply with neither
   `tool_calls` nor `invalid_tool_calls` ends it.
9. **Failures inside the loop are results.** After the first step, a model-call error
   (any exception from `invoke_model`) ends the attempt with `status: "failed"` and the
   work so far (files stay; `checks` then judge them) instead of retrying the stage and
   repaying earlier steps; `CapReachedError` still propagates. `write_file` writes
   atomically (temp file in the same folder, `os.replace`). The first human message lists
   the workspace's files (so a resumed or fix-round attempt sees what is there).
10. **Deadlines and history.** Builder calls get a 180 s deadline (setting
    `FACTORY_BUILDER_CALL_SECONDS`, default 180); in the history kept for later steps, a
    `write_file` call's `content` argument is replaced by `"<N characters written>"`.
11. **The screenshot for the reviewer:** a viewport-size (1280×800) JPEG at quality 70,
    capped at 1 MB (if larger, quality 40, then no image); the full-page PNG stays the
    artifact. `ReviewRequest` gains `screenshot: Path | None` (absolute, set by the node).
    If the call with the image fails with a provider error, the reviewer retries once
    without the image and records `"image": false` in the review entry.
12. **Process hygiene:** `WebChecker` starts the subprocess with `start_new_session=True`
    and kills the group on timeout; `python -P -m app_factory.webcheck` with cwd = the
    artifacts folder; per-operation Playwright timeouts (navigation 10 s, screenshot 10 s).
    On timeout the result still has all five items: the ones not reached are failed with
    detail `"not run"`. An `only` run writes no screenshot.
13. **Events:** at most about 20 × tools × 3 × 4 `tool_call` events per run; SSE pages of
    500 cope (the desktop ignores unknown types).
14. **Chromium missing is a failure, not a skip:** `just check` runs a `browser-ready`
    check (a one-line Playwright launch) before the tests; `browser` tests are not
    skippable.
15. Question 29 lists `.htm` and `.mjs` too. The built-in builder is "a LangChain agent"
    in the brief; here it is a LangChain tool loop written by hand around the one model
    entry point, which keeps rule 7 and needs no nested checkpointer.

## As built (task A)

`builder.py`, tests B1, B2, B3, B4, B6 (builder half), switch-offs `off_rule2_contained`
and `off_rule3_checks`. `plugs.py` is unchanged: `list_files` special-cases `""`, `"."`
and `"./"` as the workspace root (10.4); every other path goes through
`plugs.contained_path`, looked up through the module.

- **Tools.** Schemas are plain OpenAI function dicts bound with `bind_tools`; the tools are
  methods of a per-attempt session, not `@tool` closures, so no guard is bound early.
  `require_known_check` raises `builder.UnknownCheckError` (exact match, no trimming or
  case folding). Refusals read `refused: <field>: <reason>`, failures `error: <field>:
  <reason>`; fields are `path`, `content`, `name`, `files`, `size`, `tool`, `args`.
  Unknown tool names are reported as `"unknown"` in `on_tool`, never echoed.
- **Writes** check the given path and, after `contained_path`, the resolved one (a symlink
  into `.git` or onto `CLAUDE.md` is refused). The 50-file and 2 MB limits count every file
  outside `.git` (symlinks by their own size), the target's old version excluded, so an
  overwrite is allowed at the limit. 2 MB is 2 000 000 bytes of UTF-8.
- **Readings taken:** (a) `files` in the result lists the files written in this attempt, in
  first-write order, not the whole workspace. (b) 10.9's "any exception ends the attempt
  as failed" excludes `CapReachedError`, `MeterError` (the stage must still stop with
  `refused:meter`) and `AssertionError` (scripted-model errors must not be hidden); all
  three propagate. (c) `FACTORY_BUILDER_CALL_SECONDS` is read from the process
  environment at each build (not the env file; `config.py` was not in this task); an
  invalid or non-positive value falls back to 180. (d) A `run_check` result's detail is
  `detail` if the closure returns it, else the matching item's detail, cut at 200
  characters. (e) The `<findings>` block is present on every round > 0, `(none)` when
  empty; `<files>` lists at most 500 entries.

## As built (task B)

- `webcheck.py` (subprocess entry point) and `checks_web.py` (`WebChecker`), Playwright
  1.65.3. Section 10.1 as written: offline context, service workers blocked, no downloads,
  `context.route` for every request, popups closed on open, the WebRTC flag. WebSockets
  are routed too (`context.route_web_socket`, closed without a server, counted): an
  offline context alone did not cover them in the reviewer's probe.
- `file://` requests: `plugs.contained_path(root, unquoted path)` (through the module),
  a regular file, then `route.fulfill(path=…)`. A host other than empty or `localhost`,
  a folder, a symlink out, or a NUL in the path is aborted and counted in
  `no-external-requests`.
- After `load` the page gets 500 ms more for late console errors and requests.
  `console-clean` counts console `error` messages plus uncaught page errors. `has-content`'s
  detail is the number of characters of `body.innerText`, trimmed. Other details: `ok`,
  `missing`, `timeout`, `error`, `not run`, or a count.
- The child prints one JSON line per finished item, then the result. On timeout
  (`WebChecker(timeout=60.0)`, a parameter) the parent kills the process group and keeps
  the items it got: the first missing one is `timeout`, the rest `not run`. Unreadable
  output gives `error` the same way. The group is killed after every run, finished or not.
- The result gains `review_image` (10.11): `artifacts/<run>/review-r<n>.jpg`, viewport
  1280×800, JPEG 70, else 40 when over 1 MB, else null. Both image paths are taken from the
  child only under their expected names and only if the file exists, relative to the data
  folder. An `only` run writes neither image. An `only` outside `CHECK_NAMES` returns a
  failed result with no items, without starting a process.
- Measured: the 15 B5 tests take about 30 s (each check about 2 s; the hang test 4 s with
  a 4 s timeout). No Chromium process survives a test (checked per test with `pgrep`).

## As built (task C)

- `prompts.py`: `SHAPE`, `BUILDER_SYSTEM`, `REVIEWER`, `LEARNER` and `block(tag, text)`
  (escapes `<`, `>`, `&`). Shape puts the idea in an `<idea>` block; the reviewer gets
  `<rules>`, `<spec>`, `<build>`, `<checks>`, `<files>`; the learner `<correction>`,
  `<reason>`, `<spec>`, with the scope list outside the blocks. The scripted reviewer and
  learner keep their short prompts (M3 tests read them).
- **Plug choice.** `Engine` in live mode: `LiveModels` and `live_plugs()` unless the caller
  passes its own. `live_plugs()` imports `builder` and `checks_web` inside the function
  (both import `plugs`); `LiveReviewer`/`LiveLearner` import `rulebook` at call time for
  the same reason.
- **`build`** wires `run_check` (the run's checker, `only=name`, round = the build's round,
  artifacts `<data>/artifacts/<run>`) and `on_tool` (a `tool_call` event, stage `build`,
  data exactly `tool`, `outcome`, `duration_ms`).
- **`review`.** `nodes.review_image(checks, ctx)`: the latest checks' `review_image`,
  resolved, used only if it is a file inside the resolved data folder; else None.
  `ReviewRequest` gains `screenshot` and `notes` (a dict the reviewer fills). The reviewer
  is shown `reviewable(rules, screenshot=bool)`. `LiveReviewer` sends one `image_url` part
  (`data:image/jpeg;base64,…`; the MIME type follows the suffix, so a PNG would be
  `image/png`). On `openai.APIStatusError` with the image it calls once more without the
  image and without the `screenshot` rules, and sets `notes["image"] = False`.
  `keep_cited(..., screenshot=<the model saw the image>)`, so a screenshot rule is citable
  only when the image went through. The review entry gains `"image": true|false` only
  when a screenshot existed (absent otherwise, so M3 entries keep their shape).
  Readings: (a) only `APIStatusError` (the server answered 4xx/5xx) is retried without the
  image; a connection error or the deadline is not (it would fail again). (b) The
  reviewer's call deadline is 120 s, the learner's 60 s. (c) The files block lists
  `rulebook.text_files` (the code-findings reader, now public) up to 60 000 characters,
  each under `== path ==`.
- **Scenario `builtin`**: `live_plugs()` on scripted replies, keyed for every round:
  `s1` writes a tip-calculator `index.html` with an `<h1>`, `s2` runs `page-opens`, `s3`
  finishes with an `Assumptions:` list; the reviewer finds nothing. Needs Chromium.
- **Readers changed:** `off_rule8_cite` takes the `screenshot` flag; L5 now runs the live
  plugs (marked `browser`): the stub answers a request with `write_file` bound by writing a
  page, then finishing, and L5 asserts the reviewer request carries the image part. Its
  call list is `shape, builder:r0:s1, builder:r0:s2, reviewer:r0, learner`.

## As built (M2 fix 1)

Review findings on the merged M2 engine, fixed on 4 December.

- **Model calls outlast the client.** Each HTTP request of a metered call gets a timeout of
  the call's deadline plus 30 s (`models.REQUEST_MARGIN_SECONDS`, set per call through a
  context variable that the pinned clients' request hook applies). Before, the client's
  120 s cut builder calls (180 s deadline) short with `APITimeoutError`.
- **Transient provider errors are retried.** In `_run_metered`, after booking (under the
  provider's own class name), `openai.APIConnectionError` (the client's timeout included),
  429 and any 5xx become `errors.ModelTransientError`, an `EngineError`: the stage records
  a failed attempt and retries within `max_retries`. 400, 401, 403, 404 and other 4xx are
  not retried and keep their class. The connection test still reports the SDK class name
  (`APIConnectionError`). The reviewer retries a server answer (any status) with the image
  once without it, as before; a transient error with no status (no connection) is not.
  A transient error at builder step 1 retries the stage; later steps end the attempt as
  `failed` (10.9).
- **At most 10 tool calls per reply** (`builder.MAX_TOOL_CALLS_PER_STEP`); the rest are
  answered `refused: tool: at most 10 tool calls per step` (one `tool_call` event each,
  outcome `refused`). Malformed calls count toward the 10.
- **The budget is checked before each `run_check`** (`models.check_budget(sink)`, now
  public): a cap reached between checks raises `CapReachedError` and the run stops with
  `cap:time` / `cap:cost`, as before a model call.
- **No dot-paths, no agent files.** `write_file` refuses any path with a part starting
  with `.` (`..` excepted; containment refuses it), given or resolved, and any file name
  matching (case-insensitive) `claude*.md`, `agents*.md`, `gemini*.md`,
  `copilot-instructions.md`, `.cursorrules`.
- **Section 6, worst case:** review makes up to 2 calls per attempt
  (`plugs.REVIEW_CALLS_PER_ATTEMPT`: with the image, then without). Without kills 3 × (1 +
  3 × 20 + 3 × 2 + 1) = **204** (was 195); with kills `max_steps` × 20 = **800**
  (unchanged: the builder's 20 is still the largest per stage). C12 pins 204 / 800.
- **The checker's containment has a switch-off.** `test_rule2_workspace.py` calls
  `webcheck.served_file` directly (no browser) with `../`, an absolute path outside and a
  symlink out; `off_rule2_contained` turns them red. The "other host" case is not a
  containment case (the switch-off cannot break it) and lives in B5.
- **Process group:** after a clean exit `WebChecker` sends signal 0 to the group and
  SIGKILLs it only if it still exists; on timeout it kills as before.
- **Tests' Chromium check** (B5, B7) counts only Chromium processes carrying this test
  process's `FACTORY_TEST_MARK` in their environment (`tests/proc.py`), so browser tests
  in another worktree no longer fail it; unlike a parent-chain check it still finds an
  orphan reparented to init.
