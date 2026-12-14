"""P6 (ADR-013 section 5): `GET /apps`, `GET /apps/{id}`, `POST /apps/{id}/runs` return the
ADR's shapes, need the token and answer on 127.0.0.1 only; 404 and 409 bodies carry their
reasons; `RunSummary` has `app_id` and `kind` (and `idea`, `request`); an `app_changed` event
(run id `apps`) is sent."""

import time
from collections.abc import Iterator
from datetime import datetime
from typing import Any

import pytest
from fastapi.testclient import TestClient

from app_factory import api, errors, graph, types
from app_factory.config import Settings
from apps_helpers import Harness, deliver_new, harness, join
from fakes_api import APP_BUILDING, APP_DELIVERED, AUTH, make_app, parse_sse

TOKEN = "p6-test-token"
REAL_AUTH = {"Authorization": f"Bearer {TOKEN}"}
APP_KEYS = {
    "app_id",
    "title",
    "state",
    "runs",
    "waiting",
    "last_cost_usd",
    "unknown_calls",
    "updated_at",
}
REAL_APP_KEYS = APP_KEYS | {"outstanding", "icon_run", "created_at", "last_run_at", "target"}
"""The real engine's list also carries M23 and M57 fields; the fake keeps the old ones."""


# --- against the fake engine ---


def test_routes_need_the_token() -> None:
    app, _, _ = make_app()
    client = TestClient(app)
    assert client.get("/apps").status_code == 401
    assert client.get(f"/apps/{APP_DELIVERED}").status_code == 401
    resp = client.post(f"/apps/{APP_DELIVERED}/runs", json={"request": "x", "kind": "fix"})
    assert resp.status_code == 401
    bad = {"Authorization": "Bearer nope"}
    assert client.get("/apps", headers=bad).status_code == 401


def test_the_api_binds_only_to_loopback() -> None:
    with pytest.raises(errors.HostNotAllowedError):
        api.require_loopback_host("0.0.0.0")
    api.require_loopback_host("127.0.0.1")


def test_fake_shapes_and_errors() -> None:
    app, eng, _ = make_app()
    client = TestClient(app)
    body = client.get("/apps", headers=AUTH).json()
    assert {a["app_id"] for a in body} == {APP_DELIVERED, APP_BUILDING}
    assert all(set(a) == APP_KEYS for a in body)
    one = client.get(f"/apps/{APP_DELIVERED}", headers=AUTH).json()
    assert set(one) == {"app_id", "title", "state", "head", "runs", "waiting"}
    resp = client.post(
        f"/apps/{APP_DELIVERED}/runs", headers=AUTH, json={"request": "add laps", "kind": "fix"}
    )
    assert resp.status_code == 202
    assert resp.json() == {"run_id": "r-follow-1"}
    assert eng.follow_ups == [(APP_DELIVERED, "add laps", "fix", True)]
    resp = client.post(
        f"/apps/{APP_BUILDING}/runs", headers=AUTH, json={"request": "add laps", "kind": "fix"}
    )
    assert (resp.status_code, resp.json()) == (409, {"detail": "app is busy"})
    assert client.get("/apps/a-20261205-ffffff", headers=AUTH).json() == {"detail": "app not found"}
    assert client.get("/apps/a-20261205-ffffff", headers=AUTH).status_code == 404


def test_a_body_error_never_echoes_the_input() -> None:
    app, _, _ = make_app()
    client = TestClient(app)
    resp = client.post(
        f"/apps/{APP_DELIVERED}/runs",
        headers=AUTH,
        json={"request": "x", "kind": "fix", "CANARY-p6-key": "CANARY-p6-value"},
    )
    assert resp.status_code == 422
    assert "CANARY" not in resp.text
    resp = client.get("/apps/CANARY-p6", headers=AUTH)
    assert resp.status_code == 422
    assert "CANARY" not in resp.text


def test_run_summary_has_app_id_kind_idea_and_request() -> None:
    fields = types.RunSummary.model_fields
    assert {"app_id", "kind", "idea", "request"} <= set(fields)
    assert types.RunSummary.model_fields["kind"].default == "new"
    assert "app_changed" in types.EVENT_TYPES


# --- against the real engine ---


@pytest.fixture
def h(tmp_settings: Settings) -> Iterator[Harness]:
    out = harness(tmp_settings)
    yield out
    join(out.engine)
    out.engine.close()


def _client(h: Harness) -> TestClient:
    app = api.create_app(
        h.engine, h.engine.record, TOKEN, graph.graph_description(), poll_seconds=0.02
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


def test_real_shapes_and_a_follow_up_through_the_api(h: Harness) -> None:
    app_id, first = deliver_new(h.engine)
    client = _client(h)
    listed = client.get("/apps", headers=REAL_AUTH).json()
    assert len(listed) == 1
    (item,) = listed
    assert set(item) == REAL_APP_KEYS
    assert item["app_id"] == app_id
    assert item["state"] == "delivered"
    assert item["runs"] == 1
    assert item["waiting"] == 0
    assert isinstance(item["last_cost_usd"], float)
    assert item["unknown_calls"] == 0
    first_run = h.engine.record.run(first)
    assert first_run is not None
    assert datetime.fromisoformat(item["created_at"]) == first_run.created_at
    assert datetime.fromisoformat(item["last_run_at"]) == first_run.created_at
    assert item["target"] == "web-small"
    one = client.get(f"/apps/{app_id}", headers=REAL_AUTH).json()
    assert one["head"] == h.engine.record.commit_of(first)
    assert one["waiting"] == []
    assert [r["run_id"] for r in one["runs"]] == [first]
    assert one["runs"][0]["app_id"] == app_id
    resp = client.post(
        f"/apps/{app_id}/runs", headers=REAL_AUTH, json={"request": "add laps", "kind": "feature"}
    )
    assert resp.status_code == 202
    run_id = resp.json()["run_id"]
    _wait(client, run_id, "spec")
    join(h.engine)
    one = client.get(f"/apps/{app_id}", headers=REAL_AUTH).json()
    assert one["state"] == "building"
    assert [r["run_id"] for r in one["runs"]] == [run_id, first]  # newest first
    newest = one["runs"][0]
    assert newest["kind"] == "feature"
    assert newest["request"] == newest["idea"] == "add laps"
    (updated,) = client.get("/apps", headers=REAL_AUTH).json()
    assert updated["created_at"] == item["created_at"]
    assert datetime.fromisoformat(updated["last_run_at"]) == datetime.fromisoformat(
        newest["created_at"]
    )
    assert updated["target"] == "web-small"  # the follow-up has yet to record a target
    resp = client.post(
        f"/apps/{app_id}/runs", headers=REAL_AUTH, json={"request": "more", "kind": "feature"}
    )
    assert (resp.status_code, resp.json()) == (409, {"detail": "app is busy"})
    runs = client.get("/runs", headers=REAL_AUTH).json()
    assert {r["kind"] for r in runs} == {"new", "feature"}
    assert all(r["app_id"] == app_id for r in runs)


def test_app_details_ignore_a_stopped_follow_ups_icon(h: Harness) -> None:
    app_id, first = deliver_new(h.engine)
    h.engine.record.set_plan_facts(first, "flutter-android", [], [])
    client = _client(h)
    resp = client.post(
        f"/apps/{app_id}/runs", headers=REAL_AUTH, json={"request": "add laps", "kind": "feature"}
    )
    assert resp.status_code == 202
    follow_up = resp.json()["run_id"]
    _wait(client, follow_up, "spec")
    join(h.engine)

    # A stop can restore the delivered tree while leaving the follow-up's icon artifact.
    icon = h.engine.settings.artifacts_dir / follow_up / "icon" / "icon.png"
    icon.parent.mkdir(parents=True)
    icon.write_bytes(b"\x89PNG\r\n\x1a\n")
    h.engine.record.set_status(follow_up, "stopped", "cap: steps")

    one = client.get(f"/apps/{app_id}", headers=REAL_AUTH).json()
    assert one["state"] == "delivered"
    assert one["delivered_run"] == first
    assert one["target"] == "flutter-android"
    assert one["icon_run"] is None


def test_app_changed_is_sent_with_the_apps_run_id(h: Harness) -> None:
    client = _client(h)
    resp = client.post("/runs", headers=REAL_AUTH, json={"idea": "a tea timer"})
    run_id = resp.json()["run_id"]
    _wait(client, run_id, "spec")
    join(h.engine)
    app_id = h.engine.record.app_of(run_id)
    last = h.engine.record.events_after(0, "apps")[-1].seq
    with client.stream("GET", f"/events?run_id=apps&until_seq={last}", headers=REAL_AUTH) as stream:
        events = parse_sse(stream.read().decode())
    assert events
    assert all(e["event"] == "app_changed" for e in events)
    assert all(e["data"]["run_id"] == "apps" for e in events)
    assert all(e["data"]["data"] == {"app_id": app_id} for e in events)
