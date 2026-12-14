# Spike A: LangGraph + SQLite checkpointer, resume after the process is killed

Date: 2026-12-04. Result: **pass**.

## Versions (read from engine/.venv, source checked there)

- langgraph 1.2.25, langgraph-checkpoint 4.3.2, langgraph-checkpoint-sqlite 3.1.3
- aiosqlite 0.22.1 is installed (needed only by `AsyncSqliteSaver`, not used here)
- Python 3.12

## The experiment

`engine/spikes/a_resume/graph_spike.py` is a linear graph:
`shape -> approve_spec (interrupt) -> plan -> build -> checks (calls a subgraph) -> approve_result (interrupt) -> deliver`.
Each node appends `start <node>` and `end <node>` to a log file (open, write, fsync, close per
line). Interrupt nodes also log `ask <node>` just before `interrupt()`. `build` blocks until a
gate file exists (`SPIKE_BUILD_GATE`). CLI: `start`, `resume [--answer JSON]`, `status`.
Durability comes from `SPIKE_DURABILITY` (default `sync`). Every step is its own OS process.

`engine/tests/test_spike_a_resume.py` (part of `just check`):

1. `start` (process 1): runs `shape`, stops at `approve_spec`'s interrupt.
2. `resume --answer '{"approved": true}'` (process 2): runs `approve_spec`, `plan`, enters
   `build` and blocks.
3. `status` (process 3) reads the state while process 2 still holds the database:
   `next == ["build"]`, `done == [shape, approve_spec, plan]`.
4. Process 2 gets SIGKILL in the middle of `build`.
5. `resume` with no answer (process 4): reruns `build`, runs `checks`, stops at
   `approve_result`.
6. `resume --answer '"ship it"'` (process 5): runs `approve_result`, `deliver`.

Run for `sync` and `async`. A second test does the same kill under `exit`.

## Result

Pass, under both `sync` and `async`:

| line in the log | count |
|---|---|
| `end <node>` for every one of the 7 nodes | 1 |
| `start build` | 2 (killed, then rerun) |
| `start shape`, `start plan` | 1 (not rerun after the kill) |
| `start approve_spec`, `ask approve_spec` | 2 |
| `start approve_result`, `ask approve_result` | 2 |

The three spike tests take about 9.5 s together (3.3 s per kill test, 2.7 s for `exit`).
Each CLI process takes 0.6 to 1.6 s (warm or cold), almost all of it importing langgraph.

Under `exit`, the same kill loses the approval and `plan`: the next `resume` asks
`approve_spec` again (`ask approve_spec` count 3).

Extra probe (manual, 5 runs each for `sync` and `async`): `build` SIGKILLs its own process
right after `start build`, so background saves have almost no time. In all 10 runs `plan`
was not rerun. For `async` that is luck of timing, not a guarantee (see trap 3).

## How it works (from the source)

- **SqliteSaver (sync)**: `setup()` runs `PRAGMA journal_mode=WAL` and creates the
  `checkpoints` and `writes` tables. Every `put`/`put_writes` is its own committed
  transaction. The saver serialises its own use of the connection with a `threading.Lock`;
  the graph calls it from background threads, so the connection must be opened with
  `check_same_thread=False` (`from_conn_string` does that). Its `a*` methods raise
  `NotImplementedError`: async code needs `AsyncSqliteSaver`.
- **Durability** (`types.Durability`, default `"async"`):
  - `sync`: after each superstep the loop waits for the checkpoint to be written before
    the next step starts (`main.py`: `if durability_ == "sync": loop._put_checkpoint_fut.result()`).
  - `async`: the checkpoint is written on a background thread while the next step already
    runs. A finished task's writes are also saved (as "pending writes") on a background
    thread.
  - `exit`: nothing is written until the graph exits (finish, error or interrupt). Pending
    writes and intermediate checkpoints are skipped.
- **Interrupt and resume**: `interrupt(value)` raises `GraphInterrupt` the first time.
  `Command(resume=payload)` stores the payload as a `RESUME` write for the task; the node
  then **runs again from its first line**, and `interrupt()` returns the payload instead of
  raising. Any JSON value works as payload (the spike sends a dict and a string). With
  several pending interrupts, `resume` must be a map `{interrupt_id: value}` or it raises.
- **Which node runs next**: the loop loads the latest checkpoint and its pending writes.
  Tasks of the current superstep that already have saved writes are not run again; the
  rest run from their start. A node killed in the middle had no writes, so it reruns whole.
- **Reading state from a fresh process**: `graph.get_state(config)` gives `values`, `next`
  (names of nodes still to run), `tasks` (each with `.interrupts`, each with `.value` and
  `.id`), `metadata["step"]`, `interrupts`. `graph.get_state_history(config)` lists
  checkpoints newest first (9 for a full run of the spike). There is no "list threads" API:
  `saver.list(None)` walks every checkpoint; `SELECT DISTINCT thread_id FROM checkpoints`
  is the cheap way.
- **Stream modes** in this version: `values`, `updates`, `checkpoints`, `tasks`, `debug`,
  `messages`, `custom`, `tools`. `tasks` gives one event when a node starts (`id`, `name`,
  `input`, `triggers`) and one when it finishes (`result`, `error`, `interrupts`). `custom`
  carries what a node sends through `get_stream_writer()`. `updates` gives each node's
  returned dict, and `{"__interrupt__": [...]}` when the run stops for a question. `debug`
  = `checkpoints` + `tasks`. The spike streams `["tasks", "updates", "custom"]`.
- **Subgraphs**: a compiled subgraph invoked inside a node, compiled without a
  `checkpointer` argument, inherits the parent's saver and writes its own checkpoints under
  namespace `checks:<task_id>` (seen in the spike's database).

## Traps

1. **Code before `interrupt()` runs twice** (once to ask, once when answered). Anything
   paid or with side effects before an `interrupt()` is repeated; an approval node must
   only ask.
2. **A node killed in the middle reruns from its first line.** Every node with side
   effects must be idempotent or check the run record before acting.
3. **`async` (the default) can lose the last finished step** if the process dies before
   the background save lands; that step then runs again. Use `sync`.
4. **`exit` loses everything since the run was last resumed** on a kill, including the
   human's approval: the run asks again and reruns paid steps. Never use `exit`.
5. **A resume answer is not tied to a question.** `Command(resume="ok")` answers whatever
   interrupt is pending *now*: sending the spec approval twice approved the result and
   delivered (seen in a manual run of the spike CLI). Resume with `{interrupt_id: value}` only, after checking
   `get_state().tasks[].interrupts[].id`. A stale id is silently ignored (the node asks
   again); the strict check that would raise is an internal config key, not public API.
6. **A resume on a finished thread is a silent no-op**, no error. The engine must check
   `next` itself and report.
7. **Live events repeat on resume**: `tasks` emits a second "start" for the interrupt node
   when it is answered, and a killed node's "start" never gets a "finish". The event
   consumer must key on task id and treat a start without finish as "interrupted".
8. **An inner subgraph writes checkpoints into the run's database** under its own namespace
   unless compiled with `checkpointer=False` (already in LessonsLearned).
9. **A `status` reader sees only what is saved**: under `exit` the API would show the run
   still waiting for approval while it is actually building.
10. **The saver's connection is used from background threads**; open it with
    `check_same_thread=False` and do not share it with other code without the saver's lock.
11. **Each CLI process pays up to 1.6 s of import time.** Fine for a resume, too slow for a
    status call per poll: the API should be a long-lived process.

## Recommendations for ADR-002

- **Durability: `sync`.** The cost is one SQLite commit per step, negligible beside a model
  call. It makes "a finished step is saved before the next starts" true.
- **One SQLite database (WAL) for checkpoints and the run record.** The engine writes; the
  API process reads with its own connection. WAL let a third process read while the
  engine held the database, as the test shows.
- **Rule 5 (a resumed run never repeats a finished, paid step) cannot rest on the
  checkpointer alone**, because a node killed after its paid call but before it returns
  has no saved writes. So:
  - Split a paid step into small nodes, one paid call each, so a rerun repeats at most the
    call that was in flight.
  - Each paid call goes through the single model entry point (rule 7) with a key
    `(run_id, node, attempt_key)`. The entry point first looks up the run record; if the
    call is recorded as done, it returns the stored result instead of calling again. It
    records the result and its cost in one transaction right after the call returns.
  - The window between "provider answered" and "record committed" stays; a kill there
    repeats one call. Book such a call as cost unknown at worst-case estimate (rule 7).
- **Approval nodes only ask.** No work before `interrupt()`; work goes in the next node.
- **Resume by interrupt id.** The API takes `{interrupt_id, answer}`, checks the id against
  `get_state()` and refuses a stale or unknown id with a clear message, then sends
  `Command(resume={id: answer})`.
- **Events**: stream `["tasks", "updates", "custom"]`; publish node start/finish from
  `tasks`, progress from `custom`, questions from `updates["__interrupt__"]`.
- **Subgraphs and nested agents** compile with `checkpointer=False` unless they need their
  own interrupts.
- **Use the sync `SqliteSaver`** with one connection opened `check_same_thread=False`; the
  async saver is only needed if the engine's graph runs on asyncio.
