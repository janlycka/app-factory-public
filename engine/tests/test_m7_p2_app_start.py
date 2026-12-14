"""P2 (ADR-013 section 1): `start` (API `POST /runs`, typed and phone) creates the app with
the run in one transaction; the workspace folder is the run id; only a `new` run's spec sets
the app's title; `commit_sha` is recorded on delivery; app state is derived (building for
running, waiting or interrupted; delivered once any run delivered; else stopped)."""

import dataclasses
import sqlite3
import time
from collections.abc import Iterator
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app_factory import api, graph
from app_factory.caps import Caps
from app_factory.config import IdeasSettings, Settings
from app_factory.record import Record
from app_factory.runner import Engine, auto_approve
from apps_helpers import Harness, deliver_new, git, harness, workspace
from ideas_fixtures import row, write_folder

TOKEN = "p2-test-token"
AUTH = {"Authorization": f"Bearer {TOKEN}"}
IDEA = "a tea timer that rings three times and shows the cups drunk today, with a big button"


@pytest.fixture
def h(tmp_settings: Settings) -> Iterator[Harness]:
    out = harness(tmp_settings)
    yield out
    out.engine.close()


def _app_count(record: Record) -> int:
    return len(record.apps())


def test_create_run_makes_the_app_in_the_same_transaction(record: Record) -> None:
    app_id = record.create_run("r-20261205-000001", IDEA, Caps())
    app = record.app(app_id)
    assert app is not None
    assert app["title"] == IDEA[:60]
    assert app["workspace"] == "r-20261205-000001"
    assert app["origin"] is None
    assert app["state"] == "building"
    summary = record.run("r-20261205-000001")
    assert summary is not None and summary.app_id == app_id and summary.kind == "new"
    # The same run id again fails as a whole: no second app is left behind.
    with pytest.raises(sqlite3.IntegrityError):
        record.create_run("r-20261205-000001", IDEA, Caps())
    assert _app_count(record) == 1


def test_start_names_the_app_from_its_spec_and_uses_the_run_id_as_folder(h: Harness) -> None:
    run_id = h.engine.start(IDEA)
    app_id = h.engine.record.app_of(run_id)
    assert app_id is not None
    app = h.engine.record.app(app_id)
    assert app is not None
    assert app["workspace"] == run_id
    assert (h.engine.settings.workspaces_dir / run_id).is_dir()
    assert app["title"] == "Scripted app"  # set when the spec approval was reached
    assert app["state"] == "building"  # waiting
    assert h.engine.view(run_id).summary.app_id == app_id


def test_delivery_records_the_commit_and_the_app_is_delivered(h: Harness) -> None:
    app_id, run_id = deliver_new(h.engine)
    ws = workspace(h.engine, app_id)
    head = git(ws, "rev-parse", "HEAD")
    assert h.engine.record.commit_of(run_id) == head
    app = h.engine.app(app_id)
    assert app["state"] == "delivered"
    assert app["head"] == head


def test_a_follow_up_never_renames_its_app(h: Harness) -> None:
    app_id, _ = deliver_new(h.engine)
    h.shape["title"] = "Something else entirely"
    follow = h.engine.start_follow_up(app_id, "add a dark mode", "feature")
    assert h.engine.view(follow).waiting_for == "spec"
    assert h.engine.state(follow).values["spec"]["title"] == "Something else entirely"
    assert h.engine.app(app_id)["title"] == "Scripted app"
    auto_approve(h.engine, follow)
    assert h.engine.app(app_id)["title"] == "Scripted app"


def test_state_is_derived_from_the_runs(h: Harness) -> None:
    rec = h.engine.record
    # stopped: the only run's spec was rejected
    run_id = h.engine.start("a stopwatch")
    app_id = rec.app_of(run_id)
    assert app_id is not None
    h.engine.answer(run_id, "spec", {"decision": "reject"}, "t")
    assert h.engine.app(app_id)["state"] == "stopped"
    # building while running, waiting or interrupted
    for status in ("running", "waiting", "interrupted"):
        rec.set_status(run_id, status)
        assert h.engine.app(app_id)["state"] == "building", status
    rec.set_status(run_id, "stopped", "spec-rejected")
    # delivered once any run is delivered
    delivered_app, _ = deliver_new(h.engine)
    assert h.engine.app(delivered_app)["state"] == "delivered"
    states = {a["app_id"]: a["state"] for a in h.engine.apps()}
    assert states == {app_id: "stopped", delivered_app: "delivered"}


def test_post_runs_creates_the_app(h: Harness) -> None:
    app = api.create_app(h.engine, h.engine.record, TOKEN, graph.graph_description())
    client = TestClient(app)
    resp = client.post("/runs", headers=AUTH, json={"idea": "a tea timer"})
    assert resp.status_code == 202
    run_id = resp.json()["run_id"]
    deadline = time.monotonic() + 30
    while h.engine.record.run(run_id) is None or h.engine.view(run_id).waiting_for is None:
        assert time.monotonic() < deadline
        time.sleep(0.05)
    app_id = h.engine.record.app_of(run_id)
    assert app_id is not None
    body = client.get(f"/apps/{app_id}", headers=AUTH).json()
    assert [r["run_id"] for r in body["runs"]] == [run_id]
    assert body["runs"][0]["kind"] == "new"
    assert body["runs"][0]["idea"] == "a tea timer"
    assert body["runs"][0]["request"] is None
    for t in h.engine.threads:
        t.join(timeout=30)


def test_a_phone_idea_creates_its_app_with_the_phone_as_origin(
    tmp_settings: Settings, tmp_path: Path
) -> None:
    folder = tmp_path / "ideas"
    write_folder(folder, [row(1)])
    eng = Engine(dataclasses.replace(tmp_settings, ideas=IdeasSettings(folder=folder)))
    try:
        eng.ideas.poll()  # sets the baseline
        write_folder(folder, [row(1), row(2)])
        eng.ideas.poll()
        run_id = eng.ideas.start("idea-002", by="person", background=False)
        app_id = eng.record.app_of(run_id)
        assert app_id is not None
        app = eng.record.app(app_id)
        assert app is not None
        assert app["workspace"] == run_id
        assert app["origin"] == {"kind": "phone", "idea_id": "idea-002", "title": "Gadget idea-002"}
        assert app["title"] == "Scripted app"
    finally:
        eng.close()
