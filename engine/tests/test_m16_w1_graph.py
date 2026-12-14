"""W1: the graph (ADR-019 section 6). `criteria_tests` (label "Tests") sits between `plan`
and `build` for `flutter-android` only, with its retry and cap edges; there is no edge from
`approve_spec` back to `shape`; `GRAPH_NODES` and `GRAPH_EDGES` equal the compiled graph;
the Mermaid export shows the new node; a `web-small` run never enters it."""

from pathlib import Path

from app_factory import graph, nodes
from app_factory.config import Settings
from app_factory.runner import Engine, auto_approve


def _edges(kind: str) -> set[tuple[str, str, str | None]]:
    return {(e.source, e.target, e.label) for e in graph.GRAPH_EDGES if e.kind == kind}


def test_the_tests_node_and_its_edges() -> None:
    node = next(n for n in graph.GRAPH_NODES if n.id == "criteria_tests")
    assert (node.label, node.kind) == ("Tests", "stage")
    ids = [n.id for n in graph.GRAPH_NODES]
    assert ids.index("plan") < ids.index("criteria_tests") < ids.index("build")
    flow = _edges("flow")
    assert ("plan", "criteria_tests", "phone app") in flow
    assert ("plan", "build", None) in flow
    assert ("criteria_tests", "build", None) in flow
    assert [e for e in flow if e[0] == "criteria_tests"] == [("criteria_tests", "build", None)]
    assert ("criteria_tests", "criteria_tests", "retry") in _edges("retry")
    assert ("criteria_tests", "stopped", "cap") in _edges("stop")
    assert "criteria_tests" in nodes.STAGES


def test_no_edge_goes_back_from_the_approval_to_shape() -> None:
    assert not [e for e in graph.GRAPH_EDGES if (e.source, e.target) == ("approve_spec", "shape")]


def test_the_description_equals_the_compiled_graph() -> None:
    compiled = graph.build_graph().get_graph()
    ids = {n for n in compiled.nodes if not n.startswith("__")}
    assert ids == {n.id for n in graph.GRAPH_NODES}
    edges = {
        (e.source, e.target)
        for e in compiled.edges
        if not e.source.startswith("__") and not e.target.startswith("__")
    }
    assert edges == {(e.source, e.target) for e in graph.GRAPH_EDGES}


def test_the_mermaid_shows_the_node() -> None:
    text = graph.export_mermaid()
    assert "  criteria_tests[Tests]\n" in text
    assert "  plan -->|phone app| criteria_tests\n" in text
    assert "  criteria_tests --> build\n" in text


def test_a_web_run_never_enters_the_tests_stage(tmp_settings: Settings) -> None:
    engine = Engine(tmp_settings)
    try:
        run_id = engine.start("a shopping list page")
        view = auto_approve(engine, run_id)
        assert view.summary.status == "delivered"
        assert "criteria_tests" not in [s.stage for s in engine.record.stages(run_id)]
        assert "criteria_tests" not in engine.state(run_id).values
    finally:
        engine.close()


def test_the_readme_block_is_the_new_graph() -> None:
    readme = (Path(__file__).resolve().parents[2] / "README.md").read_text(encoding="utf-8")
    assert graph.export_mermaid() in readme
