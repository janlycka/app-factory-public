"""C10 (graph part): `GRAPH_NODES`/`GRAPH_EDGES` equal the compiled LangGraph's nodes and
edges; `export_mermaid()` renders the flow edges, deterministically; `factory graph` prints
it. (The README block's equality is T5's test.)

M18 I3 (ADR-021 section 4): ADR-002's node table lists every node of the graph, `icon`
included, with its kind."""

import re
from pathlib import Path

import pytest
from langgraph.graph import END, START

from app_factory import cli
from app_factory.graph import (
    GRAPH_EDGES,
    GRAPH_NODES,
    MAX_FIX_ROUNDS,
    build_graph,
    export_mermaid,
    graph_description,
)


def test_description_equals_the_compiled_graph() -> None:
    compiled = build_graph().get_graph()
    ids = {n for n in compiled.nodes if n not in (START, END)}
    assert ids == {n.id for n in GRAPH_NODES}
    assert len(GRAPH_NODES) == len(ids)

    inner = {
        (e.source, e.target, e.data or None)
        for e in compiled.edges
        if START not in (e.source, e.target) and END not in (e.source, e.target)
    }
    described = {(e.source, e.target, e.label) for e in GRAPH_EDGES}
    assert inner == described
    assert len(GRAPH_EDGES) == len(described)
    assert {(e.source, e.target) for e in compiled.edges if e.source == START} == {
        (START, "intake")
    }
    assert {e.source for e in compiled.edges if e.target == END} == {"deliver", "stopped"}


def test_edge_kinds() -> None:
    for e in GRAPH_EDGES:
        if e.kind == "retry":
            assert e.source == e.target
        elif e.kind == "stop":
            assert e.target == "stopped"
            assert e.label == "cap"
        else:
            assert e.source != e.target
    stages = {n.id for n in GRAPH_NODES if n.kind == "stage"}
    assert {e.source for e in GRAPH_EDGES if e.kind == "retry"} == stages
    assert {e.source for e in GRAPH_EDGES if e.kind == "stop"} == stages
    assert MAX_FIX_ROUNDS == 2


def test_mermaid_has_flow_edges_only() -> None:
    text = export_mermaid()
    assert text == export_mermaid()
    assert text.startswith("flowchart TD\n")
    assert "retry" not in text and "cap" not in text
    for e in GRAPH_EDGES:
        if e.kind == "flow":
            arrow = f"-->|{e.label}|" if e.label else "-->"
            assert f"  {e.source} {arrow} {e.target}\n" in text
    assert "approve_spec -->|reject| stopped" in text
    assert "review -->|fix round| build" in text
    assert graph_description().mermaid == text


def test_factory_graph_prints_the_mermaid(capsys: pytest.CaptureFixture[str]) -> None:
    assert cli.main(["graph"]) == 0
    assert capsys.readouterr().out == export_mermaid()


ADR_002 = Path(__file__).resolve().parents[2] / "docs" / "decisions" / "ADR-002-graph-contract.md"
_KINDS = {
    "stage": "stage",
    "**interrupt 1**": "approval",
    "**interrupt 2**": "approval",
    "end": "end",
}


def test_i3_adr_002_node_table_agrees_with_the_graph() -> None:
    text = ADR_002.read_text(encoding="utf-8")
    section = text[text.index("## 2. Nodes and edges") : text.index("## 3. State")]
    rows = re.findall(r"^\| `(\w+)` \| ([^|]+?) \|", section, re.MULTILINE)
    table = {node: _KINDS[kind.strip()] for node, kind in rows}
    assert table == {n.id: n.kind for n in GRAPH_NODES}
    assert "checks --phone app, round 0, checks passed--> icon -> review" in section
    assert "checks --otherwise--> review" in section
