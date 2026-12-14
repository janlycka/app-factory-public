"""Spike A: LangGraph + SqliteSaver, resume after the process is killed.

Throwaway. Each CLI call is meant to run as its own OS process:

    python graph_spike.py start  <thread_id> <db_path> <log_path>
    python graph_spike.py resume <thread_id> <db_path> <log_path> [--answer JSON]
    python graph_spike.py status <db_path> [<thread_id>]

`resume` without --answer continues a run whose process died (input None).
`resume` with --answer answers the pending interrupt (Command(resume=answer)).

Environment:
    SPIKE_DURABILITY   "sync" (default), "async" or "exit"
    SPIKE_BUILD_GATE   path of a file; `build` blocks until that file exists
                       (so a test can kill the process in the middle of build)
    SPIKE_BUILD_SELF_KILL  if set, `build` SIGKILLs its own process right after
                       "start build" (probes what "async" has saved by then)

Every node appends "start <node>" before and "end <node>" after its work to the
log file (opened, written, flushed and fsynced per line), so a test can count
executions. Interrupt nodes also log "ask <node>" right before interrupt(), to
show that code before interrupt() runs again on resume.

stdout gets one JSON line per streamed event ("tasks", "updates", "custom"),
then a final {"kind": "status", ...} line.
"""

from __future__ import annotations

import argparse
import json
import operator
import os
import signal
import sqlite3
import sys
import time
from pathlib import Path
from typing import Annotated, Any, TypedDict, cast

from langchain_core.runnables import RunnableConfig
from langgraph.checkpoint.sqlite import SqliteSaver
from langgraph.config import get_stream_writer
from langgraph.graph import END, START, StateGraph
from langgraph.graph.state import CompiledStateGraph
from langgraph.types import Command, Durability, interrupt

LOG_PATH: Path | None = None


def log(line: str) -> None:
    """Append one line to the executions log, durably (survives SIGKILL)."""
    assert LOG_PATH is not None
    fd = os.open(LOG_PATH, os.O_WRONLY | os.O_CREAT | os.O_APPEND, 0o644)
    try:
        os.write(fd, (line + "\n").encode())
        os.fsync(fd)
    finally:
        os.close(fd)


class State(TypedDict, total=False):
    idea: str
    spec_answer: Any
    result_answer: Any
    done: Annotated[list[str], operator.add]


def shape(state: State) -> State:
    log("start shape")
    get_stream_writer()({"node": "shape", "msg": "shaping"})
    log("end shape")
    return {"done": ["shape"]}


def approve_spec(state: State) -> State:
    log("start approve_spec")
    log("ask approve_spec")  # code before interrupt(): runs again on resume
    answer = interrupt({"question": "approve spec?", "idea": state.get("idea")})
    log("end approve_spec")
    return {"spec_answer": answer, "done": ["approve_spec"]}


def plan(state: State) -> State:
    log("start plan")
    log("end plan")
    return {"done": ["plan"]}


def build(state: State) -> State:
    log("start build")
    if os.environ.get("SPIKE_BUILD_SELF_KILL"):
        os.kill(os.getpid(), signal.SIGKILL)  # die at once: no time for background saves
    gate = os.environ.get("SPIKE_BUILD_GATE")
    if gate:
        deadline = time.monotonic() + 60
        while not Path(gate).exists():
            if time.monotonic() > deadline:
                raise TimeoutError("build gate never opened")
            time.sleep(0.02)
    log("end build")
    return {"done": ["build"]}


# A subgraph called from inside a node: does it write checkpoints of its own?
class SubState(TypedDict, total=False):
    n: int


def _sub_step(state: SubState) -> SubState:
    return {"n": state.get("n", 0) + 1}


_sub = StateGraph(SubState)
_sub.add_node("sub_step", _sub_step)
_sub.add_edge(START, "sub_step")
_sub.add_edge("sub_step", END)
CHECKS_SUBGRAPH = _sub.compile()  # no checkpointer argument: inherits the parent's


def checks(state: State) -> State:
    log("start checks")
    out = CHECKS_SUBGRAPH.invoke({"n": 0})
    assert out["n"] == 1
    log("end checks")
    return {"done": ["checks"]}


def approve_result(state: State) -> State:
    log("start approve_result")
    log("ask approve_result")
    answer = interrupt({"question": "approve result?"})
    log("end approve_result")
    return {"result_answer": answer, "done": ["approve_result"]}


def deliver(state: State) -> State:
    log("start deliver")
    log("end deliver")
    return {"done": ["deliver"]}


NODES = ["shape", "approve_spec", "plan", "build", "checks", "approve_result", "deliver"]


def build_graph(saver: SqliteSaver) -> CompiledStateGraph[Any, Any, Any, Any]:
    g = StateGraph(State)
    funcs = {
        "shape": shape,
        "approve_spec": approve_spec,
        "plan": plan,
        "build": build,
        "checks": checks,
        "approve_result": approve_result,
        "deliver": deliver,
    }
    for name in NODES:
        g.add_node(name, funcs[name])
    g.add_edge(START, NODES[0])
    for a, b in zip(NODES, NODES[1:], strict=False):
        g.add_edge(a, b)
    g.add_edge(NODES[-1], END)
    return g.compile(checkpointer=saver)


def open_saver(db_path: str) -> SqliteSaver:
    conn = sqlite3.connect(db_path, check_same_thread=False)
    saver = SqliteSaver(conn)
    saver.setup()
    return saver


def snapshot(graph: CompiledStateGraph[Any, Any, Any, Any], thread_id: str) -> dict[str, Any]:
    config: RunnableConfig = {"configurable": {"thread_id": thread_id}}
    st = graph.get_state(config)
    history = list(graph.get_state_history(config))
    return {
        "kind": "status",
        "thread_id": thread_id,
        "next": list(st.next),
        "done": st.values.get("done", []) if isinstance(st.values, dict) else None,
        "interrupts": [
            {"task": t.name, "value": i.value, "id": i.id} for t in st.tasks for i in t.interrupts
        ],
        "tasks": [t.name for t in st.tasks],
        "history_len": len(history),
        "step": (st.metadata or {}).get("step"),
    }


def run(graph: CompiledStateGraph[Any, Any, Any, Any], inp: Any, thread_id: str) -> None:
    config: RunnableConfig = {"configurable": {"thread_id": thread_id}}
    durability = cast(Durability, os.environ.get("SPIKE_DURABILITY", "sync"))
    for mode, chunk in graph.stream(
        inp, config, stream_mode=["tasks", "updates", "custom"], durability=durability
    ):
        print(json.dumps({"kind": mode, "data": chunk}, default=repr), flush=True)


def main(argv: list[str]) -> int:
    global LOG_PATH
    p = argparse.ArgumentParser()
    sub = p.add_subparsers(dest="cmd", required=True)
    for name in ("start", "resume"):
        sp = sub.add_parser(name)
        sp.add_argument("thread_id")
        sp.add_argument("db_path")
        sp.add_argument("log_path")
        if name == "resume":
            sp.add_argument("--answer", default=None)
    sp = sub.add_parser("status")
    sp.add_argument("db_path")
    sp.add_argument("thread_id", nargs="?")
    args = p.parse_args(argv)

    saver = open_saver(args.db_path)
    graph = build_graph(saver)

    if args.cmd == "status":
        rows = saver.conn.execute(
            "SELECT DISTINCT thread_id, checkpoint_ns FROM checkpoints ORDER BY 1, 2"
        ).fetchall()
        out: dict[str, Any] = {"kind": "threads", "threads": sorted({r[0] for r in rows})}
        out["namespaces"] = sorted({r[1] for r in rows})
        print(json.dumps(out), flush=True)
        if args.thread_id:
            print(json.dumps(snapshot(graph, args.thread_id), default=repr), flush=True)
        return 0

    LOG_PATH = Path(args.log_path)
    if args.cmd == "start":
        run(graph, {"idea": "a todo app", "done": []}, args.thread_id)
    elif args.answer is not None:
        run(graph, Command(resume=json.loads(args.answer)), args.thread_id)
    else:
        run(graph, None, args.thread_id)
    print(json.dumps(snapshot(graph, args.thread_id), default=repr), flush=True)
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
