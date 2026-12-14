"""P3 (ADR-013 section 2): a follow-up is refused (409 with the ADR's reason, nothing
created) on a busy app, an app with no delivered run, a wrong kind, an empty or over-long
request; an unknown app is 404; two parallel starts on one app create one run."""

import threading
from collections.abc import Iterator
from typing import Any

import pytest
from fastapi.testclient import TestClient

from app_factory import api, graph
from app_factory.config import Settings
from app_factory.errors import AppNotFoundError, FollowUpRefusedError
from apps_helpers import Harness, deliver_new, harness, join

TOKEN = "p3-test-token"
AUTH = {"Authorization": f"Bearer {TOKEN}"}


@pytest.fixture
def h(tmp_settings: Settings) -> Iterator[Harness]:
    out = harness(tmp_settings)
    yield out
    join(out.engine)
    out.engine.close()


def _refused(h: Harness, app_id: str, request: str, kind: str) -> str:
    before = h.engine.record.runs()
    events = len(h.engine.record.events_after(0, limit=100_000))
    with pytest.raises(FollowUpRefusedError) as info:
        h.engine.start_follow_up(app_id, request, kind)
    assert h.engine.record.runs() == before  # nothing created
    assert len(h.engine.record.events_after(0, limit=100_000)) == events
    return info.value.reason


def test_wrong_kind_empty_and_over_long_requests_are_refused(h: Harness) -> None:
    app_id, _ = deliver_new(h.engine)
    assert _refused(h, app_id, "add a dark mode", "chore") == "kind must be feature or fix"
    assert _refused(h, app_id, "add a dark mode", "new") == "kind must be feature or fix"
    assert _refused(h, app_id, "", "feature") == "request is empty"
    assert _refused(h, app_id, " \n\t ", "fix") == "request is empty"
    assert _refused(h, app_id, "x" * 4001, "feature") == "request is longer than 4000 characters"
    # exactly 4 000 characters is allowed
    run_id = h.engine.start_follow_up(app_id, "x" * 4000, "feature")
    assert h.engine.view(run_id).waiting_for == "spec"


def test_a_busy_app_is_refused(h: Harness) -> None:
    app_id, _ = deliver_new(h.engine)
    first = h.engine.start_follow_up(app_id, "add a dark mode", "feature")
    assert h.engine.view(first).waiting_for == "spec"  # waiting: busy
    assert _refused(h, app_id, "and a light mode", "feature") == "app is busy"
    h.engine.record.set_status(first, "interrupted")  # an interrupted run blocks its app
    assert _refused(h, app_id, "and a light mode", "fix") == "app is busy"


def test_an_app_with_no_delivered_run_is_refused(h: Harness) -> None:
    run_id = h.engine.start("a stopwatch")
    app_id = h.engine.record.app_of(run_id)
    assert app_id is not None
    h.engine.answer(run_id, "spec", {"decision": "reject"}, "t")
    assert _refused(h, app_id, "add laps", "feature") == "app has no delivered run"


def test_an_unknown_app_is_not_found(h: Harness) -> None:
    with pytest.raises(AppNotFoundError):
        h.engine.start_follow_up("a-20261205-ffffff", "add laps", "feature")
    with pytest.raises(AppNotFoundError):
        h.engine.app("a-20261205-ffffff")
    assert h.engine.record.runs() == []


def test_the_api_answers_409_with_the_reason_and_404(h: Harness) -> None:
    app_id, _ = deliver_new(h.engine)
    client = TestClient(api.create_app(h.engine, h.engine.record, TOKEN, graph.graph_description()))
    resp = client.post(f"/apps/{app_id}/runs", headers=AUTH, json={"request": "", "kind": "fix"})
    assert resp.status_code == 409
    assert resp.json() == {"detail": "request is empty"}
    resp = client.post(
        f"/apps/{app_id}/runs", headers=AUTH, json={"request": "x", "kind": "rewrite"}
    )
    assert resp.status_code == 409
    assert resp.json() == {"detail": "kind must be feature or fix"}
    resp = client.post(
        "/apps/a-20261205-ffffff/runs", headers=AUTH, json={"request": "x", "kind": "fix"}
    )
    assert resp.status_code == 404
    assert resp.json() == {"detail": "app not found"}


def test_two_parallel_starts_on_one_app_create_one_run(h: Harness) -> None:
    app_id, _ = deliver_new(h.engine)
    barrier = threading.Barrier(2)
    results: list[Any] = []
    lock = threading.Lock()

    def go(request: str) -> None:
        barrier.wait()
        try:
            out: Any = h.engine.start_follow_up(app_id, request, "feature", background=True)
        except FollowUpRefusedError as exc:
            out = exc
        with lock:
            results.append(out)

    threads = [threading.Thread(target=go, args=(f"feature {n}",)) for n in range(2)]
    for t in threads:
        t.start()
    for t in threads:
        t.join(timeout=30)
    join(h.engine)
    started = [r for r in results if isinstance(r, str)]
    refused = [r for r in results if isinstance(r, FollowUpRefusedError)]
    assert len(started) == 1 and len(refused) == 1
    assert refused[0].reason == "app is busy"
    runs = h.engine.app(app_id)["runs"]
    assert len(runs) == 2
    assert runs[0]["run_id"] == started[0]
    assert runs[0]["kind"] == "feature"
