"""The graph (ADR-002 section 2): nodes, edges, the compiled LangGraph and its description.

`GRAPH_NODES` and `GRAPH_EDGES` are the one description of the graph: `build_graph` takes
every node's `destinations` from `GRAPH_EDGES`, and a test checks they equal the compiled
graph. `__start__` and `__end__` are not in them; `export_mermaid()` draws those itself.
"""

from collections.abc import Callable
from typing import Any

from langgraph.checkpoint.base import BaseCheckpointSaver
from langgraph.graph import END, START, StateGraph
from langgraph.graph.state import CompiledStateGraph
from langgraph.types import Command

from app_factory import nodes
from app_factory.nodes import MAX_FIX_ROUNDS, Ctx
from app_factory.state import RunState
from app_factory.types import GraphDescription, GraphEdge, GraphNode

__all__ = [
    "GRAPH_EDGES",
    "GRAPH_NODES",
    "MAX_FIX_ROUNDS",
    "build_graph",
    "export_mermaid",
    "graph_description",
]

STAGE_IDS = (
    "intake",
    "shape",
    "layouts",
    "plan",
    "criteria_tests",
    "build",
    "checks",
    "icon",
    "review",
    "learn",
    "deliver",
)

GRAPH_NODES: list[GraphNode] = [
    GraphNode(id="intake", label="Intake", kind="stage"),
    GraphNode(id="shape", label="Shape", kind="stage"),
    GraphNode(id="layouts", label="Layouts", kind="stage"),
    GraphNode(id="approve_spec", label="Approve spec", kind="approval"),
    GraphNode(id="plan", label="Plan", kind="stage"),
    GraphNode(id="criteria_tests", label="Tests", kind="stage"),
    GraphNode(id="build", label="Build", kind="stage"),
    GraphNode(id="checks", label="Checks", kind="stage"),
    GraphNode(id="icon", label="Icon", kind="stage"),
    GraphNode(id="review", label="Review", kind="stage"),
    GraphNode(id="approve_result", label="Approve result", kind="approval"),
    GraphNode(id="learn", label="Learn", kind="stage"),
    GraphNode(id="deliver", label="Deliver", kind="stage"),
    GraphNode(id="stopped", label="Stopped", kind="end"),
]

_FLOW: list[tuple[str, str, str | None]] = [
    ("intake", "shape", None),
    ("shape", "layouts", None),
    ("layouts", "approve_spec", None),
    ("approve_spec", "plan", "approve"),
    ("approve_spec", "layouts", "adjust"),
    ("approve_spec", "stopped", "reject"),
    ("plan", "criteria_tests", "phone app"),
    ("plan", "build", None),
    ("criteria_tests", "build", None),
    ("build", "checks", None),
    ("checks", "icon", "phone app"),
    ("checks", "review", None),
    ("icon", "review", None),
    ("review", "build", "fix round"),
    ("review", "approve_result", None),
    ("approve_result", "deliver", "accept"),
    ("approve_result", "learn", "correct"),
    ("learn", "deliver", None),
]

GRAPH_EDGES: list[GraphEdge] = [
    *(GraphEdge(source=s, target=t, label=label, kind="flow") for s, t, label in _FLOW),
    *(GraphEdge(source=s, target=s, label="retry", kind="retry") for s in STAGE_IDS),
    *(GraphEdge(source=s, target="stopped", label="cap", kind="stop") for s in STAGE_IDS),
]

FIRST_NODE = "intake"
LAST_NODES = ("deliver", "stopped")
"""Nodes with an edge to `__end__` (deliver by `Command(goto=END)`, stopped by a plain edge)."""


def _destinations(node_id: str) -> dict[str, str]:
    dests = {e.target: e.label or "" for e in GRAPH_EDGES if e.source == node_id}
    if node_id == "deliver":
        dests[END] = ""
    return dests


def _stage_node(name: str, ctx: Ctx | None) -> Any:
    work = nodes.STAGES[name]

    def node(state: RunState) -> Command[str]:
        assert ctx is not None, "a graph built without a context can only be described"
        return nodes.run_stage(name, work, state, ctx)

    node.__name__ = name
    return node


def _approval_node(fn: Callable[[RunState, Ctx], Command[str]], ctx: Ctx | None) -> Any:
    def node(state: RunState) -> Command[str]:
        assert ctx is not None, "a graph built without a context can only be described"
        return fn(state, ctx)

    node.__name__ = fn.__name__
    return node


def build_graph(
    ctx: Ctx | None = None, checkpointer: BaseCheckpointSaver[Any] | None = None
) -> CompiledStateGraph[Any, Any, Any, Any]:
    """The compiled graph. Without `ctx` it can be described (`get_graph()`) but not run."""
    g: StateGraph[Any, Any, Any, Any] = StateGraph(RunState)
    for node in GRAPH_NODES:
        if node.kind == "stage":
            g.add_node(node.id, _stage_node(node.id, ctx), destinations=_destinations(node.id))
        elif node.id == "approve_spec":
            g.add_node(
                node.id,
                _approval_node(nodes.approve_spec, ctx),
                destinations=_destinations(node.id),
            )
        elif node.id == "approve_result":
            g.add_node(
                node.id,
                _approval_node(nodes.approve_result, ctx),
                destinations=_destinations(node.id),
            )
        else:
            g.add_node(node.id, nodes.stopped)
    g.add_edge(START, FIRST_NODE)
    g.add_edge("stopped", END)
    return g.compile(checkpointer=checkpointer)


def _mermaid_node(node: GraphNode) -> str:
    if node.kind == "approval":
        return f"  {node.id}{{{node.label}}}"
    if node.kind == "end":
        return f"  {node.id}([{node.label}])"
    return f"  {node.id}[{node.label}]"


def export_mermaid() -> str:
    """The graph as Mermaid text: nodes, then `flow` edges only (retry and stop edges are
    left out, as the desktop does). Deterministic."""
    lines = ["flowchart TD", "  start((start))", "  finish((end))"]
    lines += [_mermaid_node(n) for n in GRAPH_NODES]
    lines.append(f"  start --> {FIRST_NODE}")
    for e in GRAPH_EDGES:
        if e.kind != "flow":
            continue
        arrow = f"-->|{e.label}|" if e.label else "-->"
        lines.append(f"  {e.source} {arrow} {e.target}")
    lines += [f"  {n} --> finish" for n in LAST_NODES]
    return "\n".join(lines) + "\n"


def graph_description() -> GraphDescription:
    return GraphDescription(nodes=GRAPH_NODES, edges=GRAPH_EDGES, mermaid=export_mermaid())
