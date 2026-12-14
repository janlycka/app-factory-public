"""M23 E1, E2, E4 (ADR-026): `GET /outstanding` and the apps' own items, from the record.

E1: one item per run waiting at the spec or result approval, per resumable stopped run,
per waiting phone request, per proposed rule, per unopened ready pitch and per red setup
row, with fixed titles, stable ids, newest first; an answered or resumed run leaves.
E2: `GET /apps` and `GET /apps/{id}` carry the app's own items, `icon_run`, and for one
app `overview`, `runs` newest first and `pitch`.
E4: reading writes nothing (the record's dump is unchanged), makes no model call, and the
routes need the token. Offline: the scripted model."""

from __future__ import annotations

import shutil
import sqlite3
import subprocess
from collections.abc import Iterator
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient

from app_factory import api, dashboard, errors, graph, pitch, setup_check
from app_factory.config import Settings
from app_factory.record import TASTE_CAP_REASON, Record
from app_factory.runner import Engine, proposed_criteria, proposed_overrides
from apps_helpers import Harness, deliver_new, git, harness, join, workspace
from fakes_api import AUTH as FAKE_AUTH
from fakes_api import make_app

PITCH_NONE = {
    "state": "none",
    "reason": None,
    "pages": 2,
    "updated_at": None,
    "commit": None,
    "opened": False,
}

TOKEN = "m23-outstanding-token"
AUTH = {"Authorization": f"Bearer {TOKEN}"}
ITEM_KEYS = {
    "id",
    "kind",
    "title",
    "detail",
    "app_id",
    "run_id",
    "rule_id",
    "request_id",
    "since",
}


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


def _items(client: TestClient) -> list[dict[str, Any]]:
    resp = client.get("/outstanding", headers=AUTH)
    assert resp.status_code == 200
    return resp.json()


def _ids(items: list[dict[str, Any]], *kinds: str) -> list[str]:
    return [i["id"] for i in items if not kinds or i["kind"] in kinds]


def _approve_spec(engine: Engine, run_id: str) -> None:
    pending = engine.view(run_id).pending or {}
    answer: dict[str, Any] = {
        "decision": "approve",
        "overrides": proposed_overrides(pending),
        "criteria": proposed_criteria(pending),
    }
    offered = pending.get("layouts") or []
    if offered and isinstance(offered[0], dict) and offered[0].get("name"):
        answer["layout"] = str(offered[0]["name"])
    engine.answer(run_id, "spec", answer, "test")


def _dump(path: Path) -> list[str]:
    conn = sqlite3.connect(path)
    try:
        return list(conn.iterdump())
    finally:
        conn.close()


# --- E1 ---


def test_the_titles_are_fixed() -> None:
    assert dashboard.TITLES == {
        "spec": "Answer the spec",
        "result": "Approve the result",
        "resume": "Resume the run",
        "request": "Start the request",
        "rule": "Decide on a proposed rule",
        "pitch": "Look at the pitch",
        "setup": "Finish the setup",
        "mark_done": "Mark the idea done in the ideas repo",  # M56 (ADR-033)
    }


def test_a_run_moves_through_spec_and_result_and_leaves(h: Harness) -> None:
    client = _client(h)
    run_id = h.engine.start("a todo app")
    app_id = h.engine.record.app_of(run_id)
    title = h.engine.app(str(app_id))["title"]
    items = _items(client)
    assert all(set(i) == ITEM_KEYS for i in items)
    (spec,) = [i for i in items if i["kind"] == "spec"]
    assert spec == {
        "id": f"spec:{run_id}",
        "kind": "spec",
        "title": "Answer the spec",
        "detail": title,
        "app_id": app_id,
        "run_id": run_id,
        "rule_id": None,
        "request_id": None,
        "since": spec["since"],
    }
    assert _items(client) == items  # stable: the same ids and times when nothing changed
    _approve_spec(h.engine, run_id)
    items = _items(client)
    assert _ids(items, "spec", "result", "resume") == [f"result:{run_id}"]
    (result,) = [i for i in items if i["kind"] == "result"]
    assert result["title"] == "Approve the result"
    h.engine.answer(run_id, "result", {"decision": "accept"}, "test")
    assert h.engine.view(run_id).summary.status == "delivered"
    assert _ids(_items(client), "spec", "result", "resume") == []


def test_a_rejected_spec_leaves_and_is_not_resumable(h: Harness) -> None:
    client = _client(h)
    run_id = h.engine.start("a todo app")
    h.engine.answer(run_id, "spec", {"decision": "reject"}, "test")
    assert h.engine.view(run_id).summary.status == "stopped"
    assert _ids(_items(client), "spec", "result", "resume") == []


def test_an_interrupted_run_is_resumable_until_resumed(h: Harness) -> None:
    client = _client(h)
    run_id = h.engine.start("a todo app")
    h.engine.record.set_status(run_id, "interrupted")  # as after a killed process
    items = _items(client)
    assert _ids(items, "spec", "result", "resume") == [f"resume:{run_id}"]
    (item,) = [i for i in items if i["kind"] == "resume"]
    assert item["title"] == "Resume the run"
    assert item["run_id"] == run_id
    h.engine.resume(run_id)
    assert _ids(_items(client), "spec", "result", "resume") == [f"spec:{run_id}"]


def test_a_run_stopped_by_the_taste_cap_is_resumable_once_the_cap_allows(
    h: Harness, monkeypatch: pytest.MonkeyPatch
) -> None:
    client = _client(h)
    run_id = h.engine.start("a todo app")
    h.engine.record.set_status(run_id, "stopped", TASTE_CAP_REASON)
    assert _ids(_items(client), "resume") == [f"resume:{run_id}"]
    monkeypatch.setattr(h.engine.record, "taste_cap_reached", lambda at=None: True)
    assert _ids(_items(client), "resume") == []  # resuming now would do nothing


def test_a_waiting_request_until_started(h: Harness) -> None:
    app_id, _first = deliver_new(h.engine)
    client = _client(h)
    added = h.engine.record.add_request_in(
        "repo",
        7,
        idea_id="idea-002",
        app_id=app_id,
        kind="fix",
        text="It does not count laps.",
        title="Laps",
        reported_on="2026-12-05",
        at=datetime(2026, 12, 11, 12, 0, tzinfo=UTC),
    )
    assert added
    (queued,) = h.engine.record.requests_of(app_id)
    request_id = int(queued["request_id"])
    (item,) = [i for i in _items(client) if i["kind"] == "request"]
    assert item["id"] == f"request:{request_id}"
    assert item["title"] == "Start the request"
    assert item["request_id"] == request_id
    assert item["app_id"] == app_id
    assert item["since"] == "2026-12-11T12:00:00.000Z"
    run_id = h.engine.start_request(app_id, request_id, by="test", background=False)
    items = _items(client)
    assert _ids(items, "request") == []
    assert _ids(items, "spec") == [f"spec:{run_id}"]


def test_a_proposed_rule_until_decided(h: Harness) -> None:
    client = _client(h)
    proposed = [r["id"] for r in h.engine.rules("proposed")]
    assert proposed, "the demo rulebook has a proposed rule"
    items = _items(client)
    assert sorted(_ids(items, "rule")) == sorted(f"rule:{r}" for r in proposed)
    rule = next(i for i in items if i["kind"] == "rule")
    assert rule["title"] == "Decide on a proposed rule"
    assert rule["app_id"] is None
    assert rule["detail"] == h.engine.rule(rule["rule_id"])["principle"]
    h.engine.decide_rule(rule["rule_id"], "approve", by="test")
    assert rule["id"] not in _ids(_items(client), "rule")


def test_an_unopened_ready_pitch(h: Harness, monkeypatch: pytest.MonkeyPatch) -> None:
    app_id, _first = deliver_new(h.engine)
    client = _client(h)
    assert _ids(_items(client), "pitch") == []  # no pitch yet
    state = {
        **PITCH_NONE,
        "state": "ready",
        "pages": 2,
        "updated_at": "2026-12-11T13:00:00.000Z",
    }
    monkeypatch.setattr(pitch, "pitch_status", lambda _engine, _app_id: dict(state))
    (item,) = [i for i in _items(client) if i["kind"] == "pitch"]
    assert item["id"] == f"pitch:{app_id}"
    assert item["title"] == "Look at the pitch"
    assert item["since"] == "2026-12-11T13:00:00.000Z"
    state["opened"] = True
    assert _ids(_items(client), "pitch") == []
    state["opened"], state["state"] = False, "drawing"
    assert _ids(_items(client), "pitch") == []


def test_red_required_setup_rows(h: Harness) -> None:
    client = _client(h)
    service = setup_check.service_for(h.engine)
    assert service is not None
    answer = setup_check.answer(
        setup_check.facts(service.settings, service.record, service.source_key, service.probes)
    )
    red = [r for r in answer["items"] if r["ok"] is False and not r["optional"]]
    assert red, "scripted mode with no ideas source has red rows"
    items = [i for i in _items(client) if i["kind"] == "setup"]
    assert sorted(i["id"] for i in items) == sorted(f"setup:{r['id']}" for r in red)
    assert {i["detail"] for i in items} == {r["label"] for r in red}
    assert all(i["title"] == "Finish the setup" and i["app_id"] is None for i in items)


def test_newest_first() -> None:
    def item(n: int, since: str) -> dict[str, Any]:
        return {"id": f"spec:r-{n}", "since": since}

    out = dashboard.newest_first(
        [
            item(1, "2026-12-10T10:00:00.000Z"),
            item(2, "2026-12-11T10:00:00.000Z"),
            item(3, "2026-12-10T12:00:00.000Z"),
        ]
    )
    assert [i["id"] for i in out] == ["spec:r-2", "spec:r-3", "spec:r-1"]


def test_the_route_list_is_newest_first(h: Harness) -> None:
    client = _client(h)
    h.engine.start("a todo app")
    h.engine.start("a timer app")
    items = _items(client)
    times = [datetime.fromisoformat(i["since"]) for i in items]
    assert times == sorted(times, reverse=True)


# --- E2 ---


def test_apps_carry_their_own_items_and_icon_run(h: Harness) -> None:
    app_id, first = deliver_new(h.engine)
    client = _client(h)
    resp = client.post(
        f"/apps/{app_id}/runs", headers=AUTH, json={"request": "add laps", "kind": "feature"}
    )
    assert resp.status_code == 202
    second = resp.json()["run_id"]
    join(h.engine)
    other = h.engine.start("a timer app")
    other_app = h.engine.record.app_of(other)
    listed = {a["app_id"]: a for a in client.get("/apps", headers=AUTH).json()}
    assert _ids(listed[app_id]["outstanding"]) == [f"spec:{second}"]
    assert _ids(listed[str(other_app)]["outstanding"]) == [f"spec:{other}"]
    assert listed[app_id]["icon_run"] is None
    every = _ids(_items(client))
    assert all(
        i["kind"] not in ("rule", "setup") for a in listed.values() for i in a["outstanding"]
    )
    assert {f"spec:{second}", f"spec:{other}"} <= set(every)

    icon = h.engine.settings.artifacts_dir / first / "icon" / "icon.png"
    icon.parent.mkdir(parents=True, exist_ok=True)
    icon.write_bytes(b"\x89PNG\r\n\x1a\n")
    listed = {a["app_id"]: a for a in client.get("/apps", headers=AUTH).json()}
    assert listed[app_id]["icon_run"] == first

    one = client.get(f"/apps/{app_id}", headers=AUTH).json()
    assert _ids(one["outstanding"]) == [f"spec:{second}"]
    assert one["icon_run"] == first
    assert [r["run_id"] for r in one["runs"]] == [second, first]  # newest first
    # M22: the scripted shape stage draws an overview, so the app carries it
    assert one["overview"] is not None and set(one["overview"]) == {"summary", "flow", "happy_path"}
    assert one["pitch"] == PITCH_NONE


def test_icon_run_skips_a_linked_icon(tmp_path: Path) -> None:
    real = tmp_path / "elsewhere.png"
    real.write_bytes(b"png")
    linked = tmp_path / "r-1" / "icon"
    linked.mkdir(parents=True)
    (linked / "icon.png").symlink_to(real)
    drawn = tmp_path / "r-2" / "icon"
    drawn.mkdir(parents=True)
    (drawn / "icon.png").write_bytes(b"png")
    assert dashboard.icon_run(tmp_path, ["r-1", "r-2"]) == "r-2"
    assert dashboard.icon_run(tmp_path, ["r-1"]) is None


def test_overview_is_the_newest_spec_with_one(h: Harness) -> None:
    app_id, first = deliver_new(h.engine)
    overview = {"tldr": "Counts laps.", "happy_path": ["Open it", "Tap"]}
    spec = dict(h.engine.state(first).values["spec"])
    h.engine.graph.update_state(
        {"configurable": {"thread_id": first}}, {"spec": {**spec, "overview": overview}}
    )
    client = _client(h)
    one = client.get(f"/apps/{app_id}", headers=AUTH).json()
    assert one["overview"] == overview


# --- E4 ---


def test_reading_writes_nothing_and_calls_no_model(h: Harness) -> None:
    app_id, _first = deliver_new(h.engine)
    h.engine.start("a timer app")
    join(h.engine)
    client = _client(h)
    before = _dump(h.engine.settings.record_path)
    calls = len(h.engine.record.calls_since(datetime(2000, 1, 1, tzinfo=UTC)))
    for path in ("/outstanding", "/metrics", "/apps", f"/apps/{app_id}"):
        assert client.get(path, headers=AUTH).status_code == 200
    assert _dump(h.engine.settings.record_path) == before
    assert len(h.engine.record.calls_since(datetime(2000, 1, 1, tzinfo=UTC))) == calls


def test_the_routes_need_the_token(h: Harness) -> None:
    client = _client(h)
    for path in ("/outstanding", "/metrics"):
        assert client.get(path).status_code == 401
        assert client.get(path, headers={"Authorization": "Bearer nope"}).status_code == 401
    with pytest.raises(errors.HostNotAllowedError):
        api.require_loopback_host("0.0.0.0")


def test_a_fake_engine_has_no_dashboard() -> None:
    app, _, _ = make_app()
    client = TestClient(app)
    assert client.get("/outstanding", headers=FAKE_AUTH).status_code == 404
    assert client.get("/metrics", headers=FAKE_AUTH).status_code == 404


# --- the app's `run` (M23 contract, `GET /apps/{id}` also) ---


def _run(client: TestClient, app_id: str) -> dict[str, Any] | None:
    return client.get(f"/apps/{app_id}", headers=AUTH).json()["run"]


def _commit_in(ws: Path, message: str) -> str:
    git(ws, "add", "-A")
    git(ws, "commit", "-q", "-m", message)
    return git(ws, "rev-parse", "HEAD")


def test_run_serves_the_delivered_commit(h: Harness) -> None:
    app_id, first = deliver_new(h.engine)
    client = _client(h)
    head = h.engine.record.commit_of(first)
    assert head is not None
    delivered = git(workspace(h.engine, app_id), "show", f"{head}:index.html")
    run = _run(client, app_id)
    assert run is not None and run["kind"] == "web"
    path = Path(run["path"])
    export = (h.engine.settings.data_dir / "run" / app_id / head).resolve()
    assert path == export / "index.html"
    assert path.read_text().strip() == delivered.strip()
    assert _run(client, app_id) == run  # reused: the same folder


def test_run_never_opens_a_follow_up_s_unapproved_files(h: Harness) -> None:
    app_id, first = deliver_new(h.engine)
    client = _client(h)
    before = Path(_run(client, app_id)["path"]).read_bytes()  # type: ignore[index]
    resp = client.post(
        f"/apps/{app_id}/runs", headers=AUTH, json={"request": "add laps", "kind": "feature"}
    )
    second = resp.json()["run_id"]
    join(h.engine)
    _approve_spec(h.engine, second)
    assert h.engine.view(second).waiting_for == "result"
    ws = workspace(h.engine, app_id)
    (ws / "index.html").write_text("<p>UNAPPROVED</p>")  # as a follow-up's build would
    run = _run(client, app_id)
    assert run is not None
    assert Path(run["path"]).read_bytes() == before
    assert b"UNAPPROVED" not in before
    shutil.rmtree(h.engine.settings.data_dir / "run")  # a fresh export: still the commit
    run = _run(client, app_id)
    assert run is not None
    assert Path(run["path"]).read_bytes() == before
    assert h.engine.record.commit_of(first) is not None


def test_run_is_null_without_index_html_in_the_commit(h: Harness) -> None:
    app_id, first = deliver_new(h.engine)
    ws = workspace(h.engine, app_id)
    (ws / "index.html").unlink()
    h.engine.record.set_commit(first, _commit_in(ws, "no index"))
    assert _run(_client(h), app_id) is None


def test_run_is_null_when_index_html_is_a_link_out(h: Harness, tmp_path: Path) -> None:
    app_id, first = deliver_new(h.engine)
    ws = workspace(h.engine, app_id)
    outside = tmp_path / "outside.html"
    outside.write_text("<p>not the app</p>")
    (ws / "index.html").unlink()
    (ws / "index.html").symlink_to(outside)
    h.engine.record.set_commit(first, _commit_in(ws, "a link"))
    assert _run(_client(h), app_id) is None


def test_run_is_null_when_the_workspace_is_a_link_out(h: Harness, tmp_path: Path) -> None:
    app_id, _first = deliver_new(h.engine)
    ws = workspace(h.engine, app_id)
    moved = tmp_path / "moved-out"
    shutil.move(str(ws), moved)
    ws.symlink_to(moved, target_is_directory=True)
    assert _run(_client(h), app_id) is None


def test_run_refuses_a_workspace_name_out_of_the_folder(tmp_settings: Settings) -> None:
    found = {
        "app_id": "a-20261211-abc123",
        "delivered_run": "r-20261211-abc123",
        "target": "web-small",
        "workspace": "../elsewhere",
        "head": "0" * 40,
    }
    (tmp_settings.workspaces_dir.parent / "elsewhere").mkdir(parents=True)
    assert dashboard.delivered_workspace(tmp_settings.workspaces_dir, "../elsewhere") is None
    assert dashboard.run_entry(tmp_settings, found) is None


def test_run_of_an_app_not_delivered_is_null(h: Harness) -> None:
    run_id = h.engine.start("a todo app")
    app_id = h.engine.record.app_of(run_id)
    assert _run(_client(h), str(app_id)) is None


def test_run_of_a_phone_app(tmp_settings: Settings) -> None:
    found = {
        "app_id": "a-20261211-abc123",
        "delivered_run": "r-20261211-abc123",
        "target": "flutter-android",
        "workspace": "r-20261211-abc123",
        "head": "0" * 40,
    }
    assert dashboard.run_entry(tmp_settings, found) == {
        "kind": "phone",
        "run_id": "r-20261211-abc123",
    }
    assert dashboard.run_entry(tmp_settings, {**found, "delivered_run": None}) is None
    assert dashboard.run_entry(tmp_settings, {**found, "target": "something-else"}) is None


# --- review fixes: killed runs, startable requests, indexes ---


def _set_owner(path: Path, run_id: str, pid: int | None, started: int | None) -> None:
    conn = sqlite3.connect(path)
    try:
        conn.execute(
            "UPDATE runs SET status = 'running', owner_pid = ?, owner_started = ? WHERE id = ?",
            (pid, started, run_id),
        )
        conn.commit()
    finally:
        conn.close()


def test_a_run_killed_mid_stage_is_resumable_unless_held(h: Harness) -> None:
    client = _client(h)
    run_id = h.engine.start("a todo app")
    dead = subprocess.Popen(["true"])
    dead.wait()
    _set_owner(h.engine.settings.record_path, run_id, dead.pid, 1)  # a process gone
    assert _ids(_items(client), "spec", "result", "resume") == [f"resume:{run_id}"]
    _set_owner(h.engine.settings.record_path, run_id, None, None)  # no owner at all
    assert _ids(_items(client), "resume") == [f"resume:{run_id}"]
    assert h.engine.record.claim(run_id)  # this process holds it: truly running
    try:
        assert _ids(_items(client), "resume") == []
    finally:
        h.engine.record.release(run_id)
    h.engine.resume(run_id)
    assert _ids(_items(client), "spec", "result", "resume") == [f"spec:{run_id}"]


def test_a_running_run_with_no_checkpoint_is_not_resumable(h: Harness) -> None:
    client = _client(h)
    run_id = h.engine.start("a todo app")
    h.engine.answer(run_id, "spec", {"decision": "reject"}, "test")  # finished
    _set_owner(h.engine.settings.record_path, run_id, None, None)
    assert _ids(_items(client), "resume") == []


def _request(h: Harness, app_id: str, bug_id: int) -> int:
    assert h.engine.record.add_request_in(
        "repo",
        bug_id,
        idea_id="idea-002",
        app_id=app_id,
        kind="fix",
        text="It does not count laps.",
        title="Laps",
        reported_on=None,
        at=datetime(2026, 12, 11, 12, 0, tzinfo=UTC),
    )
    return int(h.engine.record.requests_of(app_id)[-1]["request_id"])


def test_a_request_is_listed_only_when_its_start_would_be_taken(h: Harness) -> None:
    client = _client(h)
    never = h.engine.start("a todo app")
    not_delivered = str(h.engine.record.app_of(never))
    _request(h, not_delivered, 1)
    assert _ids(_items(client), "request") == []  # no delivered run: 409 on start

    app_id, _first = deliver_new(h.engine, "a timer app")
    waiting = _request(h, app_id, 2)
    assert _ids(_items(client), "request") == [f"request:{waiting}"]
    resp = client.post(
        f"/apps/{app_id}/runs", headers=AUTH, json={"request": "add laps", "kind": "feature"}
    )
    assert resp.status_code == 202
    join(h.engine)
    assert _ids(_items(client), "request") == []  # busy: 409 on start


def test_the_dashboard_queries_use_indexes(record: Record) -> None:
    plans = {
        "runs": (Record.OUTSTANDING_RUNS_SQL, ("x", None, None), "r"),
        "requests": (
            Record.STARTABLE_REQUESTS_SQL.format(busy=Record._BUSY_RUN_SQL),
            (None, None),
            "q",
        ),
        "since": (Record.RUNS_SINCE_SQL, ("2026-11-11T00:00:00.000Z",), "r"),
        "calls": (Record.CALLS_SINCE_SQL, ("2026-11-11T00:00:00.000Z",), "model_calls"),
    }
    conn = sqlite3.connect(record.path)
    try:
        for name, (sql, params, table) in plans.items():
            rows = [str(r[3]) for r in conn.execute("EXPLAIN QUERY PLAN " + sql, params)]
            outer = [r for r in rows if r.startswith(("SCAN " + table, "SEARCH " + table + " "))]
            assert outer and all("USING" in r and "INDEX" in r for r in outer), (name, rows)
    finally:
        conn.close()
