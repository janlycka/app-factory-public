"""P8 (ADR-013 sections 4, 5): a waiting request starts as a follow-up on Start (`POST
/apps/{id}/requests/{request_id}/start`), or by itself under auto-start when its app is idle;
the daily cap counts ideas and requests together; never while the app is busy; a started
request cannot start twice; its spec approval still stops it. Offline: scripted model, a
folder source."""

import dataclasses
import threading
import time
from collections.abc import Iterator
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient

from app_factory import api, errors, graph
from app_factory.config import IdeasSettings, Settings
from app_factory.runner import auto_approve
from apps_helpers import Harness, deliver_new, git, harness, join, workspace
from fakes_api import APP_BUILDING, APP_DELIVERED, AUTH, REQUEST_WAITING, make_app
from requests_fixtures import bug, publish, requests_in

TOKEN = "p8-test-token"
REAL_AUTH = {"Authorization": f"Bearer {TOKEN}"}


class Clock:
    def __init__(self) -> None:
        self.now = datetime(2026, 12, 7, 9, 0, tzinfo=UTC)

    def __call__(self) -> datetime:
        return self.now


@dataclass
class Phone:
    h: Harness
    folder: Path
    clock: Clock
    app_id: str = ""
    first_run: str = ""

    @property
    def key(self) -> str:
        assert self.h.engine.ideas.source is not None
        return self.h.engine.ideas.source.key

    def poll(self) -> dict[str, Any]:
        status = self.h.engine.ideas.poll()
        join(self.h.engine)
        assert status["last_error"] is None
        return status

    def bugs(self, *rows: dict[str, Any], ideas: int = 2) -> None:
        """Publish bug 1 (below the baseline) and `rows`, then poll."""
        publish(self.folder, [bug(1), *rows], ideas=ideas)
        self.poll()

    def request_ids(self) -> list[int]:
        return [int(r["id"]) for r in requests_in(self.h.engine.record.path)]


def _phone(
    tmp_settings: Settings, tmp_path: Path, *, autostart: bool, daily_runs: int = 5
) -> Phone:
    """idea-002's run delivered (its app is the phone's app); the bugs baseline is 1."""
    folder = tmp_path / "ideas"
    publish(folder, [bug(1)], ideas=1)
    settings = dataclasses.replace(
        tmp_settings,
        ideas=IdeasSettings(folder=folder, autostart=autostart, daily_runs=daily_runs),
    )
    clock = Clock()
    h = harness(settings)
    h.engine.ideas._clock = clock  # pulls and the daily cap read this clock
    p = Phone(h, folder, clock)
    p.poll()  # baselines: idea-001, bug 1
    publish(folder, [bug(1)])
    p.poll()
    if autostart:
        (item,) = [i for i in h.engine.ideas.status()["ideas"] if i["idea_id"] == "idea-002"]
        run_id = str(item["run_id"])
    else:
        run_id = h.engine.ideas.start("idea-002", background=False)
    assert auto_approve(h.engine, run_id).summary.status == "delivered"
    app_id = h.engine.record.app_of(run_id)
    assert app_id is not None
    p.app_id, p.first_run = app_id, run_id
    return p


@pytest.fixture
def manual(tmp_settings: Settings, tmp_path: Path) -> Iterator[Phone]:
    p = _phone(tmp_settings, tmp_path, autostart=False)
    yield p
    join(p.h.engine)
    p.h.engine.close()


@pytest.fixture
def auto(tmp_settings: Settings, tmp_path: Path) -> Iterator[Phone]:
    p = _phone(tmp_settings, tmp_path, autostart=True)
    yield p
    join(p.h.engine)
    p.h.engine.close()


def _client(p: Phone) -> TestClient:
    app = api.create_app(
        p.h.engine, p.h.engine.record, TOKEN, graph.graph_description(), poll_seconds=0.02
    )
    return TestClient(app)


def _wait(client: TestClient, run_id: str, waiting_for: str) -> dict[str, Any]:
    deadline = time.monotonic() + 30
    while True:
        view = client.get(f"/runs/{run_id}", headers=REAL_AUTH).json()
        if view["waiting_for"] == waiting_for and view["summary"]["status"] == "waiting":
            return view
        assert time.monotonic() < deadline
        time.sleep(0.05)


def _start_url(app_id: str, request_id: int | str) -> str:
    return f"/apps/{app_id}/requests/{request_id}/start"


# --- Start through the API ---


def test_start_runs_the_request_as_a_follow_up(manual: Phone) -> None:
    client = _client(manual)
    manual.bugs(bug(2, kind="feature", title="Add laps", description="Count laps too."))
    (rid,) = manual.request_ids()
    listed = client.get("/apps", headers=REAL_AUTH).json()
    assert [a["waiting"] for a in listed if a["app_id"] == manual.app_id] == [1]
    one = client.get(f"/apps/{manual.app_id}", headers=REAL_AUTH).json()
    assert one["waiting"] == [
        {"request_id": rid, "kind": "feature", "title": "Add laps", "reported_on": "2026-12-05"}
    ]
    seq = manual.h.engine.record.events_after(0, "apps")[-1].seq
    resp = client.post(_start_url(manual.app_id, rid), headers=REAL_AUTH)
    assert resp.status_code == 202
    run_id = resp.json()["run_id"]
    assert set(resp.json()) == {"run_id"}
    view = _wait(client, run_id, "spec")
    join(manual.h.engine)
    summary = view["summary"]
    assert summary["kind"] == "feature"
    assert summary["request"] == summary["idea"] == "Add laps\n\nCount laps too."
    assert summary["app_id"] == manual.app_id
    assert summary["source"] == {"kind": "phone", "idea_id": "idea-002", "title": "Add laps"}
    (row,) = requests_in(manual.h.engine.record.path)
    assert (row["run_id"], row["started_by"]) == (run_id, "person")
    assert row["started_at"] is not None
    one = client.get(f"/apps/{manual.app_id}", headers=REAL_AUTH).json()
    assert one["waiting"] == []
    assert one["state"] == "building"
    assert [a["waiting"] for a in client.get("/apps", headers=REAL_AUTH).json()] == [0]
    changed = manual.h.engine.record.events_after(seq, "apps")
    assert changed and all(e.data == {"app_id": manual.app_id} for e in changed)


def test_a_started_request_cannot_start_twice(manual: Phone) -> None:
    client = _client(manual)
    manual.bugs(bug(2))
    (rid,) = manual.request_ids()
    run_id = client.post(_start_url(manual.app_id, rid), headers=REAL_AUTH).json()["run_id"]
    _wait(client, run_id, "spec")
    join(manual.h.engine)
    resp = client.post(_start_url(manual.app_id, rid), headers=REAL_AUTH)
    assert (resp.status_code, resp.json()) == (409, {"detail": "request already started"})
    # still refused once its run is delivered and the app is idle again
    assert auto_approve(manual.h.engine, run_id).summary.status == "delivered"
    resp = client.post(_start_url(manual.app_id, rid), headers=REAL_AUTH)
    assert (resp.status_code, resp.json()) == (409, {"detail": "request already started"})
    assert len(manual.h.engine.record.app_runs(manual.app_id)) == 2


def test_two_parallel_starts_create_one_run(manual: Phone) -> None:
    manual.bugs(bug(2))
    (rid,) = manual.request_ids()
    barrier = threading.Barrier(2)
    out: list[object] = []

    def start() -> None:
        barrier.wait()
        try:
            out.append(manual.h.engine.start_request(manual.app_id, rid, background=True))
        except errors.FollowUpRefusedError as exc:
            out.append(exc.reason)

    threads = [threading.Thread(target=start) for _ in range(2)]
    for t in threads:
        t.start()
    for t in threads:
        t.join(timeout=30)
    join(manual.h.engine)
    reasons = [o for o in out if not str(o).startswith("r-")]
    assert len(out) == 2 and len(reasons) == 1
    assert reasons[0] in ("request already started", "app is busy")
    assert len(manual.h.engine.record.app_runs(manual.app_id)) == 2


def test_refusals_and_not_found(manual: Phone) -> None:
    client = _client(manual)
    manual.bugs(bug(2))
    (rid,) = manual.request_ids()
    # busy: a typed follow-up waits at its spec approval
    manual.h.engine.start_follow_up(manual.app_id, "add a timer", "feature")
    resp = client.post(_start_url(manual.app_id, rid), headers=REAL_AUTH)
    assert (resp.status_code, resp.json()) == (409, {"detail": "app is busy"})
    (row,) = requests_in(manual.h.engine.record.path)
    assert row["run_id"] is row["started_by"] is row["started_at"] is None
    assert client.get(f"/apps/{manual.app_id}", headers=REAL_AUTH).json()["waiting"] != []
    # unknown request, a request of another app, unknown app, a malformed id
    resp = client.post(_start_url(manual.app_id, 999), headers=REAL_AUTH)
    assert (resp.status_code, resp.json()) == (404, {"detail": "request not found"})
    other, _ = deliver_new(manual.h.engine, "another app")
    resp = client.post(_start_url(other, rid), headers=REAL_AUTH)
    assert (resp.status_code, resp.json()) == (404, {"detail": "request not found"})
    resp = client.post(_start_url("a-20261207-ffffff", rid), headers=REAL_AUTH)
    assert (resp.status_code, resp.json()) == (404, {"detail": "app not found"})
    for bad in ("abc", "0", "-1", "1.5"):
        resp = client.post(_start_url(manual.app_id, bad), headers=REAL_AUTH)
        assert resp.status_code == 422, bad
    assert len(manual.h.engine.record.app_runs(manual.app_id)) == 2


def test_a_request_on_an_app_without_a_delivered_run_is_refused(
    tmp_settings: Settings, tmp_path: Path
) -> None:
    folder = tmp_path / "ideas"
    publish(folder, [bug(1)], ideas=1)
    settings = dataclasses.replace(tmp_settings, ideas=IdeasSettings(folder=folder))
    h = harness(settings)
    try:
        h.engine.ideas.poll()
        publish(folder, [bug(1)])
        h.engine.ideas.poll()
        run_id = h.engine.ideas.start("idea-002", background=False)
        h.engine.answer(run_id, "spec", {"decision": "reject"}, "t")
        app_id = h.engine.record.app_of(run_id)
        assert app_id is not None
        publish(folder, [bug(1), bug(2)])
        h.engine.ideas.poll()
        (row,) = requests_in(h.engine.record.path)
        with pytest.raises(errors.FollowUpRefusedError) as exc:
            h.engine.start_request(app_id, int(row["id"]))
        assert exc.value.reason == "app has no delivered run"
    finally:
        join(h.engine)
        h.engine.close()


def test_the_fake_route_needs_the_token_and_shapes() -> None:
    app, eng, _ = make_app()
    client = TestClient(app)
    url = _start_url(APP_DELIVERED, REQUEST_WAITING)
    assert client.post(url).status_code == 401
    assert client.post(url, headers={"Authorization": "Bearer nope"}).status_code == 401
    resp = client.post(url, headers=AUTH)
    assert (resp.status_code, resp.json()) == (202, {"run_id": f"r-request-{REQUEST_WAITING}"})
    assert eng.requests_started == [(APP_DELIVERED, REQUEST_WAITING, "person", True)]
    resp = client.post(url, headers=AUTH)
    assert (resp.status_code, resp.json()) == (409, {"detail": "request already started"})
    resp = client.post(_start_url(APP_BUILDING, REQUEST_WAITING), headers=AUTH)
    assert (resp.status_code, resp.json()) == (409, {"detail": "app is busy"})
    resp = client.post(_start_url(APP_DELIVERED, 8), headers=AUTH)
    assert (resp.status_code, resp.json()) == (404, {"detail": "request not found"})


# --- auto-start ---


def test_auto_start_on_an_idle_app_and_its_spec_approval_stops_it(auto: Phone) -> None:
    head = auto.h.engine.record.app(auto.app_id)["head"]  # type: ignore[index]
    auto.bugs(bug(2, kind="bug"))
    (row,) = requests_in(auto.h.engine.record.path)
    assert row["started_by"] == "auto" and row["run_id"] is not None
    run_id = str(row["run_id"])
    view = auto.h.engine.view(run_id)
    assert view.summary.status == "waiting" and view.waiting_for == "spec"
    assert [s.stage for s in view.stages] == ["intake", "shape"]  # nothing built
    assert view.summary.kind == "fix"
    auto.h.engine.answer(run_id, "spec", {"decision": "reject"}, "t")
    assert auto.h.engine.view(run_id).summary.status == "stopped"
    app = auto.h.engine.record.app(auto.app_id)
    assert app is not None and app["state"] == "delivered" and app["head"] == head
    assert git(workspace(auto.h.engine, auto.app_id), "rev-parse", "HEAD") == head
    auto.poll()  # a stopped request is not started again
    assert len(auto.h.engine.record.app_runs(auto.app_id)) == 2


def test_never_while_the_app_is_busy(tmp_settings: Settings, tmp_path: Path) -> None:
    folder = tmp_path / "ideas"
    publish(folder, [bug(1)], ideas=1)
    settings = dataclasses.replace(tmp_settings, ideas=IdeasSettings(folder=folder, autostart=True))
    h = harness(settings)
    try:
        h.engine.ideas.poll()
        publish(folder, [bug(1)])
        h.engine.ideas.poll()  # auto-starts idea-002: it waits at its spec approval
        join(h.engine)
        (summary,) = h.engine.runs()
        app_id = summary.app_id
        assert app_id is not None
        publish(folder, [bug(1), bug(2), bug(3, kind="feature")])
        h.engine.ideas.poll()
        h.engine.ideas.poll()
        join(h.engine)
        rows = requests_in(h.engine.record.path)
        assert [r["run_id"] for r in rows] == [None, None]  # the app is building
        assert len(h.engine.runs()) == 1
        assert auto_approve(h.engine, summary.run_id).summary.status == "delivered"
        h.engine.ideas.poll()  # idle now: one request starts, the oldest
        join(h.engine)
        rows = requests_in(h.engine.record.path)
        assert [r["started_by"] for r in rows] == ["auto", None]
        h.engine.ideas.poll()  # its run makes the app busy: the second waits
        join(h.engine)
        assert [r["run_id"] is None for r in requests_in(h.engine.record.path)] == [False, True]
        assert len(h.engine.runs()) == 2
    finally:
        join(h.engine)
        h.engine.close()


def test_the_daily_cap_counts_ideas_and_requests_together(
    tmp_settings: Settings, tmp_path: Path
) -> None:
    p = _phone(tmp_settings, tmp_path, autostart=True, daily_runs=2)
    engine = p.h.engine
    try:
        # idea-002 was auto-started today: 1 of 2
        p.bugs(bug(2))
        (first,) = requests_in(engine.record.path)
        assert first["started_by"] == "auto"  # 2 of 2
        day_start = p.clock.now.astimezone().replace(hour=0, minute=0, second=0, microsecond=0)
        assert engine.record.auto_started_since(p.key, day_start) == 2
        assert auto_approve(engine, str(first["run_id"])).summary.status == "delivered"
        p.bugs(bug(2), bug(3), ideas=3)  # a new request and a new idea: neither starts
        rows = requests_in(engine.record.path)
        assert rows[1]["run_id"] is None
        idea3 = [i for i in engine.ideas.status()["ideas"] if i["idea_id"] == "idea-003"]
        assert idea3[0]["run_id"] is None
        assert len(engine.runs()) == 2
        # the cap is checked in the transaction that starts the request, too
        with pytest.raises(errors.DailyCapReachedError):
            engine.start_request(
                p.app_id,
                int(rows[1]["id"]),
                by="auto",
                at=p.clock.now,
                daily_cap=(2, day_start),
            )
        assert requests_in(engine.record.path)[1]["run_id"] is None
        assert len(engine.runs()) == 2
        # a new day: both start
        p.clock.now += timedelta(days=1)
        p.poll()
        assert requests_in(engine.record.path)[1]["started_by"] == "auto"
        idea3 = [i for i in engine.ideas.status()["ideas"] if i["idea_id"] == "idea-003"]
        assert idea3[0]["run_id"] is not None
        assert len(engine.runs()) == 4
    finally:
        join(engine)
        engine.close()


def test_without_autostart_a_request_waits_for_start(manual: Phone) -> None:
    manual.bugs(bug(2))
    manual.poll()
    (row,) = requests_in(manual.h.engine.record.path)
    assert row["run_id"] is None
    assert len(manual.h.engine.record.app_runs(manual.app_id)) == 1
