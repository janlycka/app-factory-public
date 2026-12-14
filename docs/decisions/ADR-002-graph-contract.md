# ADR-002: The graph contract

- **Status:** accepted after review (see "Review" at the end)
- **Date:** 2026-12-04
- **Milestone:** M1
- **Inputs:** brief sections 3, 4, 5, 8, 11; `docs/spikes/A-resume.md`; `docs/spikes/B-live-events.md`

This record fixes what M1's tasks build against: modules and owners, the graph's nodes and
edges, the state, what each checkpoint holds, the two interrupts, the run record and its
event record, the caps, the local API, the switch-off tests and the worst-case number of
model calls. Names here are binding; a builder who needs to change one asks the planner.

## 1. Modules and owners (package `app_factory`, in `engine/src/app_factory/`)

| File | Owns | Task |
| --- | --- | --- |
| `types.py` | shared types: `ModelSlot`, `ModelCallRecord`, `CallSink`, `RunUsage`, `RunStatus`, `Event`, `RunSummary`, `EngineApi` protocol | **planner, committed before the builders** |
| `errors.py` | every error class (section 12) | **planner, committed before the builders** |
| `cost.py` | prices, token usage, `call_cost` (port of Senate `src/senate/cost.py`) | T1 |
| `models.py` | the one model entry point: deadline, budget check, metering into a `CallSink` (port of Senate `src/senate/graph/models.py`) | T1 |
| `scripted.py` | the scripted model provider (port of Senate `src/senate/graph/fake.py`) | T1 |
| `config.py` | `Settings` from the environment, data paths, `child_env()` | T2 |
| `record.py` | the run record (SQLite) | T2 |
| `caps.py` | `Caps`, `check_caps`, `worst_case_calls` (pure) | T2 |
| `api.py` | the FastAPI app, token, bind guard, SSE; tested against a fake `EngineApi` | T4 |
| `state.py`, `plugs.py`, `scenarios.py`, `nodes.py`, `graph.py`, `runner.py`, `cli.py` | the graph, the engine, the CLI | T3 (after T1, T2, T4 merge) |
| integration tests C3, C4, C9, the switch-off harness, `README.md`'s diagram block | | T5 (after T3) |

Shared files: `engine/pyproject.toml`, `justfile`, `.gitignore` belong to the planner; a
builder who needs a change asks. `engine/tests/conftest.py` belongs to T2 (fixtures:
`tmp_settings`, `record`). `engine/tests/proc.py` (the subprocess launcher, section 9)
belongs to T3.

## 2. Nodes and edges

```
START -> intake -> shape -> layouts -> approve_spec
approve_spec   --approve-->  plan     --adjust--> layouts     --reject--> stopped
plan --phone app--> criteria_tests -> build          plan -> build
build -> checks
checks --phone app, round 0, checks passed--> icon -> review
checks --otherwise--> review
review         --(findings or failed checks) and fix_round < MAX_FIX_ROUNDS-->  build   (fix round)
review         --otherwise-->  approve_result
approve_result --accept-->  deliver
approve_result --correct (with reason)--> learn -> deliver
deliver -> END
stopped -> END
every stage -> itself  (retry)      every stage -> stopped  (cap)
```

| Node | Kind | Does (tonight: scripted) | Model calls |
| --- | --- | --- | --- |
| `intake` | stage | Stores the idea as data; makes the workspace folder (idempotent) | 0 |
| `shape` | stage | Structured call: said / implied / gaps, a short spec, at most 3 questions | 1 |
| `layouts` | stage | Rough layouts for the spec approval (ADR-014); skipped for phone apps and follow-ups | 1 (+1 per adjust) |
| `approve_spec` | **interrupt 1** | Asks; on answer records it | 0 |
| `plan` | stage | Target (`web-small` unless the spec names Flutter); standards (stub: empty) | 0 |
| `criteria_tests` | stage | Phone apps only: the criteria test file, red first (ADR-019 section 6) | 0 |
| `build` | stage | `Builder` plug with workspace, spec, standards, findings, round, limits | builder's own (≤ `max_builder_calls`) |
| `checks` | stage | `Checker` plug (code, no model) | 0 |
| `icon` | stage | Phone apps only, round 0, on passing checks: an icon drawn by the model server's image model, written into the app and built once (ADR-021 section 4); a resumed run never draws again | ≤ 2 HTTP calls of one `draw_image` |
| `review` | stage | `Reviewer` plug | 1 |
| `approve_result` | **interrupt 2** | Asks; on answer records it | 0 |
| `learn` | stage | `Learner` plug: a rule with status `proposed` | 1 |
| `deliver` | stage | Workspace becomes a git repository with one commit (idempotent). **Never pushes** | 0 |
| `stopped` | end | Records the stop reason | 0 |

Routing is by `Command(goto=...)`; every node declares its destinations (`destinations=` on
`add_node`, as a dict with labels). `graph.py` exports `GRAPH_NODES` (id, label, kind
`stage`|`approval`|`end`) and `GRAPH_EDGES` (`GraphEdge`: source, target, label, kind `flow`|`retry`|`stop`);
a test checks they equal the compiled graph's nodes and edges. `export_mermaid()` renders
the `flow` edges only (retry and stop edges would clutter the diagram; the desktop hides them
too). The README's mermaid block equals `export_mermaid()` (test). `MAX_FIX_ROUNDS = 2`.

## 3. State (`state.py`)

`RunState` is a `TypedDict` (total=False) of JSON-safe values (pydantic models dumped to
dicts). No reducers: a node returns whole new lists, so a re-run node cannot double-append.

| Field | Type | Set by |
| --- | --- | --- |
| `run_id`, `idea` (data, never instructions), `idea_source` (`typed`\|`ideas-repo`) | str | start |
| `workspace` | str, absolute, under `<data>/workspaces/<run_id>` | intake |
| `spec` | `title`, `said`, `implied`, `gaps` (lists), `text`, `questions` (≤ 3) | shape |
| `spec_approval` | `decision` (`approve`\|`reject`), `answers`, `edited_text`, `by` | approve_spec |
| `plan` | `target` (`web-small`\|`flutter-android`), `standards` | plan |
| `fix_round` | int (round of the latest build), starts 0 | build |
| `builds` | list of `round`, `status` (`done`\|`limit`\|`failed`), `summary`, `assumptions`, `files` | build |
| `checks` | list of `round`, `passed`, `items` [`name`, `passed`, `detail`] | checks |
| `reviews` | list of `round`, `findings` [`rule_id`, `what`, `reason`] | review |
| `result_decision` | `decision` (`accept`\|`correct`), `correction`, `reason`, `by` | approve_result |
| `proposed_rule` | `id`, `principle`, `reason`, `status` (always `proposed`) | learn |
| `delivered` | `workspace`, `commit` | deliver |
| `stop_reason` | `cap:steps`, `cap:time`, `cap:cost`, `cap:retries`, `spec-rejected` | stopped |

**What a checkpoint holds:** with `durability="sync"`, the full state above after every node,
before the next starts. Costs, durations and events are **not** state: they are in the run
record, written as they happen, so a call paid inside a node that was then killed counts.

## 4. The two interrupts

Both nodes call `interrupt(payload, response_schema=<Answer model>)` first, with **no side
effect before it** (Spike A trap 1: code before `interrupt()` runs again on resume). The
`waiting_for_approval` event is written by the **runner** after `invoke` returns at an
interrupt (with `dedupe_key = f"{run_id}:{kind}:wait:{interrupt_id}"`), not by the node.
After `interrupt` returns, the node records the approval (`Record.record_approval`) and the
`approval_given` event (dedupe key by interrupt id), then routes.

- `approve_spec`: payload `{"kind": "spec", "spec": ..., "questions": [...]}`; answer
  `SpecAnswer` (`extra="forbid"`): `decision` `approve`|`reject`, `answers: dict[str,str]`,
  `edited_text: str | None`. Who answered (`by`) is a parameter of `Engine.answer`, not part of the answer.
- `approve_result`: payload `{"kind": "result", "build", "checks", "findings",
  "assumptions", "cost": {"known_usd", "unknown_calls"}}`; answer `ResultAnswer`:
  `decision` `accept`|`correct`, `correction`, `reason`; `correct` without a non-empty
  `correction` and `reason` is invalid (a model validator).

`Engine.answer(run_id, kind, answer, by)`: (1) `claim` the run; (2) `get_state()`; `next`
must be non-empty and the one pending interrupt must be of `kind`, else
`RunNotWaitingError` (Spike A trap 6); (3) validate `answer` with the Answer model, else
`InvalidAnswerError` (field names only); (4) resume with
`Command(resume={interrupt.id: answer})`, never a bare `Command(resume=answer)` (trap 5);
(5) release the claim. A `publish` approval is a third kind, outside the graph (section 8).

## 5. The run record (`record.py`, `<data>/factory.sqlite`)

Checkpoints are in a separate file, `<data>/checkpoints.sqlite`. Both WAL. Every record write
is its own short transaction; usable from several processes.

Tables: `schema_version` (one row); `runs` (id, idea, created_at, updated_at, status,
stop_reason, caps JSON, owner_pid, owner_started, owner_thread); `stages` (run_id, stage,
round, attempt, started_at, ended_at, outcome `ok`|`failed`|`killed`|`capped`, error class);
`events` (seq INTEGER PRIMARY KEY AUTOINCREMENT, run_id, at, type, stage, data JSON,
dedupe_key UNIQUE NULL); `model_calls` (run_id, stage, round, attempt, role, model_id, at,
duration_ms, outcome, input_tokens, output_tokens, cost_usd NULL, cost_status);
`approvals` (run_id, kind `spec`|`result`|`publish`, decision, by, at, interrupt_id).

Run `status` (`RunStatus`): `running`, `waiting`, `stopped`, `delivered`, `interrupted`
(owner process gone; resumable).

**The event record** (one `events` row = one SSE event):

```json
{"seq": 41, "run_id": "r-20261204-1a2b3c", "at": "2026-12-04T23:10:05.123Z",
 "type": "stage_finished", "stage": "build",
 "data": {"round": 1, "attempt": 1, "duration_ms": 812, "outcome": "ok",
          "cost_usd": 0.0, "unknown_calls": 0}}
```

Closed set of types: `run_started`, `stage_started` (`round`, `attempt`), `stage_finished`
(`round`, `attempt`, `duration_ms`, `outcome` ok|failed|killed|capped, `cost_usd`,
`unknown_calls`, `error` class name), `waiting_for_approval` (`kind`), `approval_given`
(`kind`, `decision`, `by`), `model_call` (`role`, `model_id`, `outcome`, `duration_ms`,
`cost_usd`|null, `cost_status`), `run_resumed` (`pid`), `run_stopped` (`reason`),
`run_finished` (`outcome` delivered|stopped; always a run's last event). `cost_usd: null`
means unknown, never 0. **No content in events**: no idea, spec or builder text; only ids,
names, numbers and class names. `seq` is global, increasing, never reused. Clients key a
stage by (`stage`, `round`, `attempt`).

```python
def open_record(path: Path) -> Record                    # creates or migrates
class Record:
    def create_run(self, run_id: str, idea: str, caps: Caps) -> None
    def caps(self, run_id: str) -> Caps
    def set_status(self, run_id: str, status: RunStatus, stop_reason: str | None = None) -> None
    def claim(self, run_id: str) -> bool        # BEGIN IMMEDIATE; owner = (pid, process start time, thread id)
    def release(self, run_id: str) -> None
    def stage_started(self, run_id: str, stage: str, round: int) -> int          # attempt number
    def stage_finished(self, run_id: str, stage: str, round: int, attempt: int,
                       outcome: StageOutcome, error: str | None = None) -> None
    def close_killed(self, run_id: str) -> int  # open rows -> `killed`, ended_at = that run's latest event time
    def sink(self, run_id: str, stage: str, round: int, attempt: int) -> CallSink
    def record_approval(self, run_id: str, kind: str, decision: str, by: str,
                        interrupt_id: str | None) -> None
    def has_approval(self, run_id: str, kind: str, decision: str) -> bool
    def append_event(self, run_id: str, type: str, stage: str | None, data: dict[str, object],
                     dedupe_key: str | None = None) -> int | None   # None when deduped
    def events_after(self, after: int, run_id: str | None = None, limit: int = 500) -> list[Event]
    def usage(self, run_id: str) -> RunUsage
    def runs(self) -> list[RunSummary]
    def run(self, run_id: str) -> RunSummary | None
    def stages(self, run_id: str) -> list[StageRow]
```

`claim` takes the run when it has no owner, the owner is this very thread, or the owner
process is gone (pid not alive, or alive with a different start time from `/proc/<pid>/stat`:
pid reuse); otherwise False. The runner holds an in-process lock per run as well, and
releases the claim whenever `invoke` returns (at an interrupt or the end), so the CLI can
answer a run the API started.

`usage(run_id)` → `RunUsage`: `steps` = number of `stages` rows; `seconds` = sum over rows
of (`ended_at` − `started_at`), closed rows only (killed rows are closed by `close_killed`
on resume, so their time counts); `cost_known_usd` = sum of `model_calls.cost_usd` where
known; `unknown_calls` = count where unknown; `failed_attempts` = {(stage, round): count of
`failed` rows}. It sums `model_calls`, never per-stage columns.

## 6. Caps (`caps.py`, hard rule 4)

```python
@dataclass(frozen=True)
class Caps:
    max_steps: int = 40            # stage executions, all attempts and kills included
    max_seconds: float = 1800.0    # working time; waiting at an approval does not count
    max_cost_usd: float = 2.00     # known cost + unknown_calls * UNKNOWN_CALL_WORST_USD
    max_retries: int = 2           # failed attempts allowed per stage and round: 1 + 2 attempts
    max_builder_calls: int = 20    # model calls per build attempt
UNKNOWN_CALL_WORST_USD = 0.50
def check_caps(caps: Caps, usage: RunUsage, stage: str, round: int) -> str | None
def check_budget(caps: Caps, usage: RunUsage) -> str | None      # cost and time only, before each model call
def worst_case_calls(caps: Caps, per_stage_calls: Mapping[str, int], fix_rounds: int) -> WorstCase
```

`check_caps` is the **only** place that decides a cap: `cap:steps` when `steps >=
max_steps`, `cap:time`, `cap:cost`, `cap:retries` when `failed_attempts[(stage, round)] >
max_retries`. The `stage` wrapper (`nodes.py`) calls `caps.check_caps(...)` (through the
module, so a switch-off plugin can patch it) at the entry of every stage; a reason → the
stage records a `capped` row, does no work and returns `Command(goto="stopped",
update={"stop_reason": reason})`. A stage that raises `EngineError` records a `failed` row and
returns `Command(goto=<itself>)`; the next entry's `check_caps` stops it when retries are
used up. Inside a stage, `models.py` calls a budget callback before **every** model call
(`caps.check_budget` on fresh `Record.usage`); a reason raises `CapReachedError`, which the
wrapper turns into a `capped` row and the `stopped` route. So one build stage cannot overshoot
by more than one call. Caps come from `Settings` (`FACTORY_MAX_*`), are stored in
`runs.caps` at start and read back on resume.

## 7. The model entry point and the scripted model (`models.py`, `scripted.py`)

Ported from Senate with the in-memory `Recorder` replaced by a `CallSink` (in `types.py`):

```python
class CallSink(Protocol):
    def budget(self) -> str | None                 # a cap reason, or None
    def book(self, call: ModelCallRecord) -> None  # writes model_calls + a model_call event
def invoke_model(model, messages, *, seconds: float, what: str, role: str, sink: CallSink) -> AIMessage
def invoke_structured(model, schema, messages, *, seconds, what, role, sink) -> S
```

Each checks `sink.budget()` first (`CapReachedError`), runs the call under the wall-clock
deadline in a daemon thread, and books it once whatever happens (ok, deadline, error); an
unreported cost is booked `cost_usd=None`, `cost_status="unknown"`, never 0. Scripted ids
(`scripted-*`) cost 0 with status `scripted`. No live provider in M1 (no `langchain-openai`).

`ScriptedModels(replies: Mapping[str, AIMessage | Callable[[], AIMessage]])` is a
`ModelProvider` whose replies are **keyed by role and not consumed**: the role names the
round, e.g. `shape`, `builder:r0`, `reviewer:r1`, `learner`. So a new process after a kill
gets the same reply for the same role (a queue would restart and shift the script). It
records each call and whether it ran under the deadline. `scenarios.py` (T3) defines named
scripts — `happy` (one finding citing rule `demo-001` in `reviewer:r0`, none in `r1`),
`always-fail-build`, `priced`, `unknown-cost`, `slow-build` (the builder blocks until a gate
file exists, as in Spike A) — chosen by `Settings.scenario` (`FACTORY_SCENARIO`), which a
subprocess inherits.

## 8. Hard rules in M1 and their switch-off tests

One plugin per guard, `engine/tests/off_<name>.py`, with `TARGET = "tests/<file>.py"`. Each
target file holds only tests that depend on that guard. `test_switch_off.py` (T5) runs
`pytest -p off_<name> <TARGET> --junitxml=...` in a subprocess for every plugin, asserts that
**every** test in the target failed (zero passed), and asserts the plugins below exist.

**Guards are called through their module at call time** (`caps.check_caps(...)`,
`config.child_env(...)`, a thin FastAPI dependency that calls `api.require_token(...)`),
never imported by name or bound as a default argument, so patching the module attribute
switches them off. `runner.DURABILITY` is read at each `invoke`.

**Across processes:** a plugin, when imported, also appends its module name to the env var
`FACTORY_TEST_PLUGINS`. `tests/proc.py` starts the CLI as
`python -c "import os, importlib, sys; [importlib.import_module(m) for m in os.environ.get('FACTORY_TEST_PLUGINS','').split(',') if m]; from app_factory.cli import main; sys.exit(main())"`
with `PYTHONPATH=tests`, so the child process carries the same switch-off. (`pythonpath =
["tests"]` is set in pytest's config.)

| Plugin | Guard | Target test (the test goes red with the guard off because …) |
| --- | --- | --- |
| `off_rule1_build` | `nodes.require_spec_approved(state)`, first line of `build` | `test_rule1_build.py`: calling `nodes.build` on a state without an approved spec raises `NotApprovedError` and writes nothing; a graph run started from such a state (via `update_state` + a `Command(goto="build")`) is refused |
| `off_rule1_publish` | `runner.require_publish_approval(record, run_id)` in `Engine.publish` | `test_rule1_publish.py`: `publish` without a `publish` approval raises and the fake `Publisher` was not called; with `Engine.approve_publish(run_id, by)` it is called once; `deliver` never calls it |
| `off_rule4` | `caps.check_caps` | `test_rule4_caps.py`: four tests, one per cap; each ends `stopped` with its reason |
| `off_rule5` | `runner.DURABILITY == "sync"` (plugin sets `"exit"`) | `test_rule5_resume.py`: two real kills, see C6 |
| `off_rule9_token` | `api.require_token` | `test_rule9_token.py`: every route 401 without / with a wrong token |
| `off_rule9_host` | `api.require_loopback_host` (a **bind** check in `serve()`, not per request) | `test_rule9_host.py`: `serve(host="0.0.0.0")` and `"::"` raise `HostNotAllowedError` before binding |
| `off_rule9_env` | `config.child_env()` strips `OPENROUTER_API_KEY`, `FACTORY_API_TOKEN`, `GITHUB_TOKEN`, `GH_TOKEN` and every `*_API_KEY`/`*_TOKEN` from any builder or check subprocess's environment; `config.check_layout(settings)` refuses a layout where the env file or the token file is the workspace root or lies inside it, compared after resolving symlinks (a builder's own reads are contained by rule 2's resolve check) | `test_rule9_env.py` |

## 9. The engine (`runner.py`) and the CLI (`cli.py`)

```python
DURABILITY: Literal["sync", "async", "exit"] = "sync"
class Engine:            # implements types.EngineApi
    def __init__(self, settings: Settings, *, plugs: Plugs | None = None,
                 models: ModelProvider | None = None) -> None
    def start(self, idea: str, *, source: str = "typed") -> str     # runs until an interrupt or the end
    def answer(self, run_id: str, kind: Literal["spec", "result"], answer: dict[str, object], by: str) -> RunView
    def resume(self, run_id: str) -> RunView        # close_killed, run_resumed event, invoke(None)
    def view(self, run_id: str) -> RunView          # summary + stages + pending interrupt payload
    def approve_publish(self, run_id: str, by: str) -> None
    def publish(self, run_id: str) -> None
```

`SqliteSaver` with `durability=DURABILITY` read at call time (Spike A: `async` can lose the
last finished step; `exit` loses everything since the last resume, approval included),
`thread_id = run_id`. Nested graphs, if any, compile with `checkpointer=False`. After every
`invoke` the runner sets the run status (`waiting`/`stopped`/`delivered`) and writes
`waiting_for_approval` or `run_finished`; then releases the claim.

`deliver` and `intake` tolerate a second run: `deliver` checks for an existing repository and
commit first; git runs with `-c user.name=App Factory -c user.email=factory@localhost`;
workspaces are under `<data>/workspaces/` (git-ignored, so no repository nests in this one).

CLI, all offline tonight: `factory run "<idea>" [--auto-approve]`; `factory answer <run> spec
--approve [--answers JSON] | --reject`; `factory answer <run> result --accept | --correct TEXT
--reason TEXT`; `factory resume <run>`; `factory runs`; `factory show <run>`; `factory graph`;
`factory serve [--port N]`. `--auto-approve` is allowed **only in scripted mode** and records
`by="cli-auto"`. Every output line of a scripted run starts with or includes `[scripted]`.

## 10. The local API (`api.py`, hard rule 9)

As built by T4: `create_app(engine: EngineApi, events: EventSource, token: str, graph:
GraphDescription, *, poll_seconds=0.25) -> FastAPI` (`EventSource` is a protocol with
`Record.events_after`'s signature) and `serve(app, host="127.0.0.1", port=8765)`, which calls
`require_loopback_host(host)` before binding. `factory serve` builds the app with
`load_or_create_token(<data>/api-token, FACTORY_API_TOKEN)` and calls `api.serve`. API
answers are recorded `by="api"`. Tests end an SSE stream with `until_seq=N`. Every HTTP request
passes a pure-ASGI `TokenMiddleware` before routing and before its body is read (fix 2),
which calls `api.require_token(header, token)` at request time (bearer, `hmac.compare_digest`). Token from
`FACTORY_API_TOKEN`, or generated and written to `<data>/api-token` with mode 0600.
Background runs use a thread per call; the in-process lock per run serialises them.

| Route | Returns |
| --- | --- |
| `GET /graph` | `{"nodes": [...], "edges": [...], "mermaid": str}` |
| `GET /runs` | run summaries |
| `POST /runs` `{"idea": str}` | 202 `{"run_id"}`; the run proceeds in the background |
| `GET /runs/{id}` | `RunView` (summary, stages with durations/costs/outcomes, pending payload) |
| `POST /runs/{id}/answer` `{"kind", "answer"}` | 202; 404 unknown run; 409 not waiting on that kind or busy; 422 invalid |
| `POST /runs/{id}/resume` | 202; 409 if busy or finished |
| `GET /events?after=&run_id=` | SSE via `fastapi.sse.EventSourceResponse`: replay from the record after `after` (or `Last-Event-ID`; `after` wins), then poll the record every 0.25 s; `id` = seq, `event` = type, `data` = one JSON line; FastAPI's `: ping` keepalive |

Error bodies name fields and reasons, never echo rejected input.

## 11. Worst-case model calls per run

Without kills: per attempt shape 1, build ≤ `max_builder_calls` (20), review 1, learn 1;
build and review run in 1 + `MAX_FIX_ROUNDS` = 3 rounds; each stage and round has up to 1 +
`max_retries` = 3 attempts. Bound = 3 × (1 + 3 × 20 + 3 × 1 + 1) = **195**. That path needs
42 stage executions, so with the step cap of 40 the real bound is lower; 195 is an upper bound.

With kills: a killed stage counts a step but no failed attempt, and its calls are made again.
Every stage execution makes at most 20 calls, so the bound is `max_steps` × 20 = **800**.
In practice the budget check before every call binds first: at most `max_cost_usd /
UNKNOWN_CALL_WORST_USD` = 4 unknown-cost calls, plus as many known-cost calls as fit in 2.00
USD. `worst_case_calls` returns both numbers; C12 pins 195 and 800. The per-call ledger that
would stop a killed stage from paying again is proposed for M2.

*4 December (M2 fix 1, ADR-005):* review makes up to 2 calls per attempt (with the
screenshot, then once without it), so the bound without kills is 3 × (1 + 3 × 20 + 3 × 2 +
1) = **204**; with kills it stays **800**. C12 pins 204 and 800.

## 12. Errors (`errors.py`)

`EngineError` (base). Model layer (ported): `ModelNotConfiguredError`, `ModelDeadlineError`,
`StructuredOutputError`, `MeterError`; fake only, `AssertionError` subclasses:
`ScriptExhaustedError`, `ScriptError`. Engine: `CapReachedError(reason)`, `NotApprovedError`,
`WorkspaceEscapeError`, `HostNotAllowedError`, `RunNotFoundError`, `RunNotWaitingError`,
`RunBusyError`, `InvalidAnswerError`, `LayoutError`. Messages name fields, ids and classes,
never user or model text.

## 13. Readings taken (also in `docs/questions-for-jan.md`)

A rejected spec stops the run. A correction goes to `learn`, then `deliver`. Failed checks
send the build back like findings do (within the fix rounds). The scripted finding cites a
demo rule id (`demo-001`) so M3's "drop findings without an approved rule" will keep it once
the demo rulebook has that rule.

## 14. Not in M1

The real builder, real checks, the rulebook and reviewer, the inbox, the live provider
(`langchain-openai`), rule 2's guard on the built-in builder's tools (the scripted builder
already writes through a contained-path helper), rules 3, 6, 7, 8 and 10's switch-off tests,
the per-call ledger, a `factory publish` command (publishing is an `Engine` method only).

## Review

A fresh read-only reviewer read the first draft (before the spikes merged) and returned 25
findings. All were taken: the switch-off across processes (`FACTORY_TEST_PLUGINS`), guards
called through their module, one plugin per guard with "every test red", a rule 5 test that
shows a paid step repeating, retry arithmetic with `check_caps` as the one decider, the kill
bound (800), killed stages' time, a budget check before every call, the `CallSink` seam and
`types.py` committed first, `RunUsage`, T4 against a fake engine and a T5 integration task,
file owners, role-keyed scripted replies that survive a restart, resume by interrupt id,
`response_schema`, claim release and pid reuse, answer ordering, a `publish` approval kind,
the workspace/env half of rule 9, a bind-only host check, the record's missing columns,
idempotent `deliver`, a direct C8 test, the two readings above, and `--auto-approve` in
scripted mode only.

## As built (M1, T3)

- The rule 4 switch-off (`off_rule4`) patches `caps.check_caps` **and** `caps.check_budget`:
  both are rule 4's guard (entry check and in-stage budget check); with only one removed, the
  other still stops the cost test.
- The approval nodes write a stage row and `stage_started`/`stage_finished` events (round 0,
  about 0 ms) after the answer arrives, only when the deduped `approval_given` event is new.
  They count as steps; they do not check caps.
- `NotApprovedError` is not retried: the attempt is recorded `failed`, the run is set
  `stopped` with reason `refused:not-approved` (added to section 3's list), and the error is
  raised. Any other unexpected exception closes the row as `failed`, sets the run
  `interrupted` (resumable) and is raised.
- The approval node learns who answered and the interrupt id from
  `config["configurable"]` (`answered_by`, `interrupt_id`). After a kill between taking the
  answer and saving the checkpoint, the resumed node records `by="unknown"`.
- `interrupt(..., response_schema=Model)` in langgraph 1.2.25 validates the resume value and
  returns the model; an invalid value raises `ValidationError` and saves nothing.
  `Engine.answer` validates first anyway.
- Run ids `r-YYYYMMDD-xxxxxx`; recursion limit per invoke `max_steps * 2 + 20`.
- Additions: `Engine.close()`, `Engine.state()`, `Engine.threads`, `runner.auto_approve`,
  `runner.validate_answer`; `nodes.Ctx`, `Attempt`, `run_stage` (stage work functions take
  `(state, ctx, at=None)` and return `(update, goto)`); `ShapeReply`, `ReviewReply`,
  `RuleReply` in `state.py`.
- `deliver` runs git with `-c commit.gpgsign=false -c core.hooksPath=/dev/null` besides the
  identity, in `config.child_env()`.
- The cost-cap test uses a test-only looping builder plug, since the scripted builder makes
  one call per attempt.

## As built (M1, fix 1: review findings)

- Rule 4 in a stage: `usage().seconds` also counts each open stage row's time so far
  (`now - started_at`, by the record's clock), so the budget check before every model call
  stops a running stage with `cap:time`, not only the next stage's entry.
- Section 5's closed set of event types gains `run_interrupted` (`error`: class name only),
  written when an unexpected error leaves a run `interrupted`, in the foreground or in a
  background thread. It is not a run's last event in the `run_finished` sense: the run can
  be resumed.
- `config.child_env` also strips names ending in `_KEY`, `_PASSWORD`, `_CREDENTIALS`,
  `_SECRET_ACCESS_KEY` and names starting with `AWS_SECRET`.
- `MeterError` is no longer an `EngineError`: a call that may have been paid but was not
  booked is not retried. The attempt is recorded `failed` (`MeterError`) and the run stops
  with reason `refused:meter` (added to section 3's list).
- `record_approval`: another decision for the same (run, kind, interrupt id) replaces the
  row (a re-answer after a kill inside the approval node); the same decision again keeps
  the first row. The `approval_given` dedupe key includes the decision.
- Publish approvals are bound to the delivered commit: record schema 2 adds
  `approvals.commit_sha` (migrated from 1 by `ALTER TABLE`), `Record.approval_commits`;
  `approve_publish` raises `RunNotWaitingError` before delivery and records the delivered
  commit; `require_publish_approval(record, run_id, commit)` needs an approval for that
  commit.
- `deliver` commits whenever there is no HEAD or `git status --porcelain` shows changes, so
  changes made after an earlier commit are delivered; with no changes, no new commit.
- `Engine.close(timeout=30.0)` waits for the background threads; if one is still alive it
  logs a warning and closes nothing (the database is never closed under a live run).

## As built (M1, fix 2: review findings)

- The token is checked by `api.TokenMiddleware`, a pure-ASGI middleware that calls `api.require_token(header, token)` through the module for every HTTP request before routing or body parsing (no route dependency any more): without the token an unknown path, a wrong method or a malformed body answers 401 `{"detail": {"error": "unauthorized"}}`; `require_token` raises `api.Unauthorized`; WebSockets are closed (1008), lifespan passes through; every entry in `app.routes` is an `APIRoute`.
- `load_or_create_token` refuses an existing token file whose mode is not 0600 (`PermissionError`, names the path and mode) and a token shorter than 32 characters from the file or `FACTORY_API_TOKEN` (`ValueError`, names the file or variable, never the token).
- `factory serve` ends on SIGTERM within about 4 s: uvicorn gets `timeout_graceful_shutdown=2` (an open event stream used to keep the process alive after the port was freed), and the CLI turns uvicorn's re-raised SIGTERM into exit 0 so `engine.close(2.0)` runs; a run still going ends as if killed between steps and is resumed after a restart.

## As built (later milestones): the event set

The closed set of section 5 has grown: `run_interrupted` (M1 fix 1), `rule_proposed`
(ADR-003), `tool_call` (`tool`, `outcome` ok|refused|error, `duration_ms`; ADR-005).
