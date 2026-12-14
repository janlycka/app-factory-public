"""C8a, hard rule 1 (build): nothing is built before the spec is approved. Switch-off:
`off_rule1_build` (every test here goes red)."""

from collections.abc import Iterator
from pathlib import Path

import pytest
from langchain_core.runnables import RunnableConfig
from langgraph.types import Command

from app_factory import nodes
from app_factory.caps import Caps
from app_factory.config import Settings
from app_factory.errors import NotApprovedError
from app_factory.runner import Engine
from app_factory.state import RunState

RUN = "r-20261204-0a0b0c"


@pytest.fixture
def engine(tmp_settings: Settings) -> Iterator[Engine]:
    engine = Engine(tmp_settings)
    engine.record.create_run(RUN, "a todo app", Caps())
    yield engine
    engine.close()


def _state(engine: Engine, approval: dict[str, str] | None) -> RunState:
    ws = engine.settings.workspaces_dir / RUN
    ws.mkdir(parents=True)
    state: RunState = {
        "run_id": RUN,
        "idea": "a todo app",
        "workspace": str(ws),
        "spec": {"title": "Todo", "text": "A todo app.", "questions": []},
        "plan": {"target": "web-small", "standards": []},
        "builds": [],
        "checks": [],
        "reviews": [],
    }
    if approval is not None:
        state["spec_approval"] = approval
    return state


@pytest.mark.parametrize("approval", [None, {"decision": "reject", "by": "cli"}])
def test_build_without_approved_spec_raises_and_writes_nothing(
    engine: Engine, approval: dict[str, str] | None
) -> None:
    state = _state(engine, approval)
    with pytest.raises(NotApprovedError):
        nodes.build(state, engine.ctx)
    assert list(Path(state.get("workspace", "")).iterdir()) == []
    assert engine.record.usage(RUN).unknown_calls == 0
    assert engine.record.events_after(0, RUN) == []


def test_graph_run_sent_to_build_without_approval_is_refused(engine: Engine) -> None:
    state = _state(engine, None)
    cfg: RunnableConfig = {"configurable": {"thread_id": RUN}}
    engine.graph.update_state(cfg, dict(state), as_node="plan")
    with pytest.raises(NotApprovedError):
        engine.graph.invoke(Command(goto="build"), cfg, durability="sync")
    assert list(Path(state.get("workspace", "")).iterdir()) == []
    rows = engine.record.stages(RUN)
    assert [(r.stage, r.outcome, r.error) for r in rows] == [
        ("build", "failed", "NotApprovedError")
    ]
    assert not [e for e in engine.record.events_after(0, RUN) if e.type == "model_call"]
