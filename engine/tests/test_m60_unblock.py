"""M60 B1, B4: a stopped run can be restarted from its stopped stage (never repeating a
finished, paid step), with the cap that stopped it raised when the person asks; or deleted
(`discarded`: kept on disk, off `GET /runs` and the counts). Both through the local API with
its token; a running run can be neither."""

import time
from collections import Counter
from collections.abc import Iterator
from dataclasses import replace
from typing import Any

import pytest
from fastapi.testclient import TestClient

from app_factory import api, graph, guard, nodes
from app_factory import caps as caps_mod
from app_factory.caps import CAP_COST, CAP_STEPS, CAP_TIME, Caps
from app_factory.config import Settings
from app_factory.errors import (
    CapReachedError,
    GuardStopError,
    MeterError,
    RunNotResumableError,
    RunNotWaitingError,
)
from app_factory.plugs import BuildRequest, contained_path
from app_factory.runner import Engine, auto_approve, proposed_criteria, proposed_overrides
from app_factory.types import RunUsage, RunView
from apps_helpers import Harness, deliver_new, git, harness, join, workspace

TOKEN = "m60-test-token"
AUTH = {"Authorization": f"Bearer {TOKEN}"}


@pytest.fixture
def h(tmp_settings: Settings) -> Iterator[Harness]:
    # Two steps: intake and shape run, the run stops at layouts' entry (cap:steps).
    out = harness(replace(tmp_settings, caps=Caps(max_steps=2)))
    yield out
    join(out.engine)
    out.engine.close()


@pytest.fixture
def free(tmp_settings: Settings) -> Iterator[Harness]:
    out = harness(tmp_settings)
    yield out
    join(out.engine)
    out.engine.close()


def _client(h: Harness) -> TestClient:
    app = api.create_app(
        h.engine, h.engine.record, TOKEN, graph.graph_description(), poll_seconds=0.02
    )
    return TestClient(app)


def _settled(client: TestClient, run_id: str, h: Harness) -> dict[str, Any]:
    join(h.engine)
    deadline = time.monotonic() + 30
    while True:
        view = client.get(f"/runs/{run_id}", headers=AUTH).json()
        if view["summary"]["status"] != "running":
            return view
        assert time.monotonic() < deadline
        time.sleep(0.05)


def _stopped_at_layouts(h: Harness) -> str:
    run_id = h.engine.start("a todo app")
    view = h.engine.view(run_id)
    assert (view.summary.status, view.summary.stop_reason) == ("stopped", CAP_STEPS)
    assert h.engine._stopped_at(run_id) == "layouts"  # pyright: ignore[reportPrivateUsage]
    return run_id


def _calls(h: Harness, run_id: str) -> Counter[str]:
    return Counter(str(c["stage"]) for c in h.engine.record.model_calls(run_id))


# --- B1: resume a stopped run ---


def test_resume_raises_the_cap_and_restarts_at_the_stopped_stage(h: Harness) -> None:
    run_id = _stopped_at_layouts(h)
    paid = _calls(h, run_id)
    assert paid["shape"] >= 1  # intake makes no model call
    client = _client(h)
    # M60 review F5: the confirmation names the cap and the stop (its stage rows) it saw
    rows = len(h.engine.record.stages(run_id))
    body = {"raise_cap": True, "cap": CAP_STEPS, "stage_rows": rows}
    assert client.post(f"/runs/{run_id}/resume", json=body).status_code == 401
    resp = client.post(f"/runs/{run_id}/resume", headers=AUTH, json=body)
    assert resp.status_code == 202
    view = _settled(client, run_id, h)
    # B4: back on the line at its stage: past layouts, waiting at the spec approval.
    assert view["summary"]["status"] == "waiting"
    assert view["waiting_for"] == "spec"
    assert h.engine.record.caps(run_id).max_steps == 4  # 3 used, half as much again
    # hard rule 5: intake and shape finished and were paid once; neither ran again
    rows = Counter((r.stage, r.outcome) for r in h.engine.record.stages(run_id))
    assert rows[("intake", "ok")] == 1 and rows[("shape", "ok")] == 1
    after = _calls(h, run_id)
    assert after["intake"] == paid["intake"] and after["shape"] == paid["shape"]
    raised = [e for e in h.engine.record.events_after(0, run_id) if e.type == "caps_raised"]
    assert len(raised) == 1
    assert raised[0].data["cap"] == CAP_STEPS
    assert raised[0].data["max_steps"] == {"from": 2, "to": 4}


def test_resume_without_raising_stops_again_at_the_same_cap(h: Harness) -> None:
    run_id = _stopped_at_layouts(h)
    h.engine.resume(run_id)
    view = h.engine.view(run_id)
    assert (view.summary.status, view.summary.stop_reason) == ("stopped", CAP_STEPS)
    assert h.engine.record.caps(run_id).max_steps == 2


def test_raise_cap_on_a_stop_that_is_no_cap_is_refused(free: Harness) -> None:
    run_id = free.engine.start("a todo app")
    free.engine.answer(run_id, "spec", {"decision": "reject"}, "t")
    assert free.engine.view(run_id).summary.stop_reason == "spec-rejected"
    client = _client(free)
    body = {"raise_cap": True, "cap": "spec-rejected"}
    resp = client.post(f"/runs/{run_id}/resume", headers=AUTH, json=body)
    assert resp.status_code == 409
    assert resp.json()["detail"] == {
        "error": "run not resumable",
        "reason": "no cap stopped this run",
    }


def test_a_rejected_spec_restarts_at_its_approval(free: Harness) -> None:
    run_id = free.engine.start("a todo app")
    free.engine.answer(run_id, "spec", {"decision": "reject"}, "t")
    paid = _calls(free, run_id)
    client = _client(free)
    assert client.post(f"/runs/{run_id}/resume", headers=AUTH).status_code == 202
    view = _settled(client, run_id, free)
    assert view["summary"]["status"] == "waiting"
    assert view["waiting_for"] == "spec"
    assert view["summary"]["stop_reason"] is None
    assert _calls(free, run_id) == paid  # nothing paid ran again
    # the restarted approval takes its answer: the run goes on to the end
    assert auto_approve(free.engine, run_id).summary.status == "delivered"


def test_a_delivered_run_is_not_resumed(free: Harness) -> None:
    _, run_id = deliver_new(free.engine)
    resp = _client(free).post(f"/runs/{run_id}/resume", headers=AUTH)
    assert resp.status_code == 409


# --- B1, B4: discard ---


def test_discard_keeps_everything_and_takes_the_run_off_the_lists(h: Harness) -> None:
    run_id = _stopped_at_layouts(h)
    client = _client(h)
    assert [r["run_id"] for r in client.get("/runs", headers=AUTH).json()] == [run_id]
    assert client.post(f"/runs/{run_id}/discard").status_code == 401
    resp = client.post(f"/runs/{run_id}/discard", headers=AUTH)
    assert resp.status_code == 200
    summary = resp.json()["summary"]
    assert summary["status"] == "discarded"
    assert summary["stop_reason"] == CAP_STEPS  # why it stopped stays readable
    # B4: off the line's list at once; still there when asked for
    assert client.get("/runs", headers=AUTH).json() == []
    every = client.get("/runs", headers=AUTH, params={"discarded": "true"}).json()
    assert [(r["run_id"], r["status"]) for r in every] == [(run_id, "discarded")]
    # nothing erased: its record, stages, trace and app stay
    assert h.engine.record.stages(run_id)
    assert client.get(f"/runs/{run_id}/trace", headers=AUTH).status_code == 200
    assert client.get(f"/runs/{run_id}", headers=AUTH).status_code == 200
    assert h.engine.record.app_of(run_id) is not None
    assert any(e.type == "run_discarded" for e in h.engine.record.events_after(0, run_id))
    # a deleted run cannot be resumed or deleted again
    resp = client.post(f"/runs/{run_id}/resume", headers=AUTH)
    assert (resp.status_code, resp.json()["detail"]["error"]) == (409, "run not resumable")
    assert client.post(f"/runs/{run_id}/discard", headers=AUTH).status_code == 409


def test_a_discarded_waiting_run_takes_no_answer(free: Harness) -> None:
    run_id = free.engine.start("a todo app")
    assert free.engine.view(run_id).summary.status == "waiting"
    client = _client(free)
    assert client.post(f"/runs/{run_id}/discard", headers=AUTH).status_code == 200
    resp = client.post(
        f"/runs/{run_id}/answer",
        headers=AUTH,
        json={"kind": "spec", "answer": {"decision": "reject"}},
    )
    assert resp.status_code == 409
    assert free.engine.view(run_id).summary.status == "discarded"


def test_a_delivered_run_is_not_discarded(free: Harness) -> None:
    _, run_id = deliver_new(free.engine)
    resp = _client(free).post(f"/runs/{run_id}/discard", headers=AUTH)
    assert (resp.status_code, resp.json()["detail"]["error"]) == (409, "run not resumable")


def test_a_running_run_can_be_neither_resumed_nor_discarded(h: Harness) -> None:
    run_id = _stopped_at_layouts(h)
    client = _client(h)
    # held by its worker thread (as a running run is): both answer busy
    lock = h.engine._lock(run_id)  # pyright: ignore[reportPrivateUsage]
    assert lock.acquire(timeout=1)
    try:
        for route in ("resume", "discard"):
            resp = client.post(f"/runs/{run_id}/{route}", headers=AUTH)
            assert (resp.status_code, resp.json()["detail"]["error"]) == (409, "run busy")
    finally:
        lock.release()
    # status `running` with no checkpoint yet (just created, its first step to come): no
    # discard either (a `running` row with a checkpoint and no owner: review F8 below)
    fresh = h.engine._create("a notes app", "typed")  # pyright: ignore[reportPrivateUsage]
    resp = client.post(f"/runs/{fresh}/discard", headers=AUTH)
    assert (resp.status_code, resp.json()["detail"]["error"]) == (409, "run busy")


# --- review findings (Codex, 14 Dec): F1-F9 ---


def _approve_spec(engine: Engine, run_id: str) -> RunView:
    view = engine.view(run_id)
    pending = view.pending or {}
    answer: dict[str, Any] = {
        "decision": "approve",
        "overrides": proposed_overrides(pending),
        "criteria": proposed_criteria(pending),
    }
    offered = pending.get("layouts") or []
    if offered and isinstance(offered[0], dict) and offered[0].get("name"):
        answer["layout"] = str(offered[0]["name"])
    return engine.answer(run_id, "spec", answer, "t")


def _rejected_follow_up(engine: Engine, app_id: str, request: str = "add a footer") -> str:
    run_id = engine.start_follow_up(app_id, request, "feature")
    assert engine.view(run_id).waiting_for == "spec"
    engine.answer(run_id, "spec", {"decision": "reject"}, "t")
    assert engine.view(run_id).summary.stop_reason == "spec-rejected"
    return run_id


def _refused(fn: Any, reason_part: str) -> None:
    with pytest.raises(RunNotResumableError) as exc:
        fn()
    assert reason_part in exc.value.reason


def test_f1_a_stopped_follow_up_does_not_restart_while_another_run_holds_its_app(
    free: Harness,
) -> None:
    app_id, _ = deliver_new(free.engine)
    a = _rejected_follow_up(free.engine, app_id)
    b = free.engine.start_follow_up(app_id, "add a header", "feature")
    assert free.engine.view(b).waiting_for == "spec"
    _refused(lambda: free.engine.resume(a), "another run")
    assert free.engine.view(a).summary.status == "stopped"
    assert free.engine.view(a).summary.stop_reason == "spec-rejected"


def test_f1_a_stopped_follow_up_does_not_restart_on_a_moved_app(free: Harness) -> None:
    app_id, _ = deliver_new(free.engine)
    a = _rejected_follow_up(free.engine, app_id)
    b = free.engine.start_follow_up(app_id, "add a header", "feature")
    assert auto_approve(free.engine, b).summary.status == "delivered"
    _refused(lambda: free.engine.resume(a), "folder")
    assert free.engine.view(a).summary.status == "stopped"


def test_f2_a_second_stop_that_stashed_the_build_blocks_the_restart(free: Harness) -> None:
    app_id, _ = deliver_new(free.engine)
    a = _rejected_follow_up(free.engine, app_id)  # first stop: before build, no stash
    free.engine.resume(a)
    assert free.engine.view(a).waiting_for == "spec"
    free.builder.stop_after_write = True  # build writes, then the guard stops the run
    _approve_spec(free.engine, a)
    view = free.engine.view(a)
    assert view.summary.status == "stopped" and view.summary.stop_reason != "spec-rejected"
    stops = [e for e in free.engine.record.events_after(0, a) if e.type == "run_stopped"]
    assert len(stops) == 2 and stops[-1].data.get("stash")  # each stop has its own event
    free.builder.stop_after_write = False
    _refused(lambda: free.engine.resume(a), "git stash")


def test_f3_a_meter_refusal_is_not_restarted(
    free: Harness, monkeypatch: pytest.MonkeyPatch
) -> None:
    def boom(*args: Any, **kwargs: Any) -> Any:
        raise MeterError("meter")

    monkeypatch.setattr(nodes, "_layouts_call", boom)
    run_id = free.engine.start("a todo app")
    assert free.engine.view(run_id).summary.stop_reason == nodes.METER_REFUSED
    monkeypatch.undo()
    _refused(lambda: free.engine.resume(run_id), "cost meter")
    assert free.engine.view(run_id).summary.status == "stopped"


def test_f4_a_restart_never_pays_again_for_a_finished_call_of_the_stopped_stage(
    free: Harness, monkeypatch: pytest.MonkeyPatch
) -> None:
    def capped(*args: Any, **kwargs: Any) -> Any:
        raise CapReachedError(CAP_COST)

    monkeypatch.setattr(nodes, "_overview_call", capped)  # after shape's own paid call
    run_id = free.engine.start("a todo app")
    assert free.engine.view(run_id).summary.stop_reason == CAP_COST
    paid = _calls(free, run_id)
    assert paid["shape"] == 1
    monkeypatch.undo()
    _refused(lambda: free.engine.resume(run_id, raise_cap=True, cap=CAP_COST), "pay again")
    assert _calls(free, run_id) == paid
    assert free.engine.record.caps(run_id) == free.engine.settings.caps  # nothing raised


def test_f5_a_stale_confirmation_raises_no_cap(h: Harness) -> None:
    run_id = _stopped_at_layouts(h)
    rows = len(h.engine.record.stages(run_id))
    client = _client(h)
    # the dialog showed another cap: refused, nothing raised
    resp = client.post(
        f"/runs/{run_id}/resume",
        headers=AUTH,
        json={"raise_cap": True, "cap": CAP_COST, "stage_rows": rows},
    )
    assert resp.status_code == 409
    assert h.engine.record.caps(run_id).max_steps == 2
    # the dialog showed an earlier stop (fewer stage rows): refused
    resp = client.post(
        f"/runs/{run_id}/resume",
        headers=AUTH,
        json={"raise_cap": True, "cap": CAP_STEPS, "stage_rows": rows - 1},
    )
    assert resp.status_code == 409
    # raise_cap without naming the cap: refused
    resp = client.post(f"/runs/{run_id}/resume", headers=AUTH, json={"raise_cap": True})
    assert resp.status_code == 409
    assert h.engine.record.caps(run_id).max_steps == 2
    assert not [e for e in h.engine.record.events_after(0, run_id) if e.type == "caps_raised"]


def test_f6_discarding_a_built_follow_up_frees_its_app_and_keeps_its_changes(
    free: Harness, monkeypatch: pytest.MonkeyPatch
) -> None:
    app_id, _ = deliver_new(free.engine)
    inner = free.builder.inner

    def writes(req: BuildRequest) -> dict[str, Any]:
        contained_path(req.workspace, "footer.html").write_text("<footer>f</footer>\n")
        return inner.build(req)

    monkeypatch.setattr(free.builder, "build", writes)
    a = free.engine.start_follow_up(app_id, "add a footer", "feature")
    assert _approve_spec(free.engine, a).waiting_for == "result"
    monkeypatch.undo()
    ws = workspace(free.engine, app_id)
    assert git(ws, "status", "--porcelain")  # the build's changes, not yet committed
    free.engine.discard(a)
    assert git(ws, "status", "--porcelain") == ""
    assert f"App Factory run {a} discarded" in git(ws, "stash", "list")  # recoverable
    b = free.engine.start_follow_up(app_id, "add a header", "feature")
    view = free.engine.view(b)
    assert view.summary.stop_reason is None and view.waiting_for == "spec"


def test_f7_recovery_does_not_bring_back_a_discarded_run(
    free: Harness, monkeypatch: pytest.MonkeyPatch
) -> None:
    app_id, _ = deliver_new(free.engine)

    def broken(*args: Any, **kwargs: Any) -> None:
        raise RuntimeError("no first checkpoint")

    monkeypatch.setattr(free.engine, "_launch", broken)
    with pytest.raises(RuntimeError):
        free.engine.start_follow_up(app_id, "add a footer", "feature")
    monkeypatch.undo()
    (a,) = free.engine.record.open_follow_ups()
    free.engine.record.set_status(a, "interrupted")
    assert not free.engine.has_checkpoint(a)
    free.engine.discard(a)
    assert free.engine.recover_idea_run(a) is False  # listed before the discard
    join(free.engine)
    assert free.engine.view(a).summary.status == "discarded"


def test_f8_a_stop_saved_but_not_recorded_can_be_restarted_or_deleted(h: Harness) -> None:
    run_id = _stopped_at_layouts(h)
    h.engine.record.set_status(run_id, "running")  # the process died before `_after`
    view = h.engine.resume(run_id, raise_cap=True, cap=CAP_STEPS)
    assert view.summary.status == "waiting" and view.waiting_for == "spec"
    other = h.engine.start("a notes app")
    h.engine.record.set_status(other, "running")
    assert h.engine.discard(other).summary.status == "discarded"


def test_f8_a_delivery_saved_but_not_recorded_is_still_refused(free: Harness) -> None:
    _, run_id = deliver_new(free.engine)
    free.engine.record.set_status(run_id, "running")
    with pytest.raises(RunNotWaitingError):
        free.engine.resume(run_id)
    _refused(lambda: free.engine.discard(run_id), "delivered")
    assert free.engine.view(run_id).summary.status == "delivered"


@pytest.mark.parametrize(
    ("cap", "field"),
    [(CAP_COST, "max_cost_usd"), (CAP_TIME, "max_seconds"), (CAP_STEPS, "max_steps")],
)
def test_f9_raising_a_zero_cap_gives_a_positive_one(cap: str, field: str) -> None:
    zero = Caps(max_cost_usd=0.0, max_seconds=0.0, max_steps=0)
    after = caps_mod.raised(zero, RunUsage(), cap)
    assert after is not None and getattr(after, field) > 0


def test_f9_a_cap_that_cannot_go_higher_is_not_raised() -> None:
    endless = Caps(max_cost_usd=float("inf"), max_seconds=float("inf"))
    assert caps_mod.raised(endless, RunUsage(), CAP_COST) is None
    assert caps_mod.raised(endless, RunUsage(), CAP_TIME) is None


def test_a_guard_stop_is_not_restarted_but_can_be_deleted(
    free: Harness, monkeypatch: pytest.MonkeyPatch
) -> None:
    # hard rule 11: a build the guard stopped (here a file back to an earlier state)
    why = guard.reason("loop:file", Caps())

    def loops(req: BuildRequest) -> dict[str, Any]:
        raise GuardStopError("loop:file", why, "index.html")

    monkeypatch.setattr(free.builder, "build", loops)
    run_id = free.engine.start("a todo app")
    view = _approve_spec(free.engine, run_id)
    assert (view.summary.status, view.summary.stop_reason) == ("stopped", why)
    paid = _calls(free, run_id)
    client = _client(free)
    resp = client.post(f"/runs/{run_id}/resume", headers=AUTH)
    assert resp.status_code == 409
    assert resp.json()["detail"] == {
        "error": "run not resumable",
        "reason": "stopped by the loop guard; start a new fix instead",
    }
    assert free.engine.view(run_id).summary.status == "stopped"
    assert _calls(free, run_id) == paid
    resp = client.post(f"/runs/{run_id}/discard", headers=AUTH)
    assert (resp.status_code, resp.json()["summary"]["status"]) == (200, "discarded")
