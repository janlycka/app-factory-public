"""P6 (ADR-007 section 4): `GET /ideas`, `POST /ideas/poll`, `POST /ideas/{id}/start` with the
shapes and codes of the contract, token required; `idea_received` on the event stream;
`source` on `/runs`; the lifespan poller runs on an injected interval, survives a failing
poll (`last_error` without the token), stops on shutdown, and is off without a source. CLI
`factory ideas`, `poll`, `start`."""

import dataclasses
import time
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import httpx
import pytest
from fastapi.testclient import TestClient

from app_factory import api, graph, ideas
from app_factory.config import IdeasSettings, Settings
from app_factory.runner import Engine
from fakes_api import parse_sse
from ideas_fixtures import REPO, TOKEN, FakeGitHub, row, write_folder
from proc import run_factory, run_id_of

API_TOKEN = "p6-test-token-0123456789abcdef0123456789"
AUTH = {"Authorization": f"Bearer {API_TOKEN}"}
WAIT = 30.0
KEYS = {"enabled", "autostart", "source", "last_poll_at", "last_error", "baseline", "ideas"}
ITEM_KEYS = {"idea_id", "title", "state", "run_id", "skipped_reason", "received_at"}


@pytest.fixture
def folder(tmp_path: Path) -> Path:
    f = tmp_path / "ideas"
    write_folder(f, [row(1)])
    return f


@pytest.fixture
def engine(tmp_settings: Settings, folder: Path) -> Iterator[Engine]:
    eng = Engine(dataclasses.replace(tmp_settings, ideas=IdeasSettings(folder=folder)))
    yield eng
    eng.close()


def _app(engine: Engine, interval: float = 3600) -> Any:
    return api.create_app(
        engine,
        engine.record,
        API_TOKEN,
        graph.graph_description(),
        poll_seconds=0.05,
        ideas=engine.ideas,
        ideas_interval=interval,
    )


@pytest.fixture
def client(engine: Engine) -> TestClient:
    return TestClient(_app(engine))


def _join(engine: Engine) -> None:
    for t in engine.threads:
        t.join(timeout=WAIT)


def test_routes_need_the_token(client: TestClient) -> None:
    assert client.get("/ideas").status_code == 401
    assert client.post("/ideas/poll").status_code == 401
    assert client.post("/ideas/idea-001/start").status_code == 401


def test_get_and_poll_shapes(client: TestClient, folder: Path) -> None:
    body = client.get("/ideas", headers=AUTH).json()
    assert set(body) == KEYS
    assert body["enabled"] is True and body["autostart"] is False
    assert body["source"] == "folder"
    assert body["last_poll_at"] is None and body["baseline"] is None
    resp = client.post("/ideas/poll", headers=AUTH)
    assert resp.status_code == 200
    assert resp.json()["baseline"] == "idea-001"
    write_folder(folder, [row(1), row(2)])
    body = client.post("/ideas/poll", headers=AUTH).json()
    (item,) = body["ideas"]
    assert set(item) == ITEM_KEYS
    assert item["idea_id"] == "idea-002" and item["state"] == "pulled"
    assert client.get("/ideas", headers=AUTH).json()["ideas"] == body["ideas"]


def test_start_codes_and_source_on_runs(client: TestClient, engine: Engine, folder: Path) -> None:
    client.post("/ideas/poll", headers=AUTH)
    write_folder(folder, [row(1), row(2), row(3, status="done")])
    client.post("/ideas/poll", headers=AUTH)
    assert client.post("/ideas/idea-099/start", headers=AUTH).status_code == 404
    assert client.post("/ideas/idea-003/start", headers=AUTH).status_code == 409
    assert client.post("/ideas/not an id/start", headers=AUTH).status_code in (404, 422)
    resp = client.post("/ideas/idea-002/start", headers=AUTH)
    assert resp.status_code == 202
    run_id = resp.json()["run_id"]
    again = client.post("/ideas/idea-002/start", headers=AUTH)
    assert again.status_code == 409
    assert again.json() == {"detail": {"error": "idea already started or not pulled"}}
    _join(engine)
    runs = client.get("/runs", headers=AUTH).json()
    assert runs[0]["source"] == {"kind": "phone", "idea_id": "idea-002", "title": "Gadget idea-002"}
    view = client.get(f"/runs/{run_id}", headers=AUTH).json()
    assert view["summary"]["source"]["kind"] == "phone"
    typed = client.post("/runs", headers=AUTH, json={"idea": "typed"}).json()["run_id"]
    _join(engine)
    assert client.get(f"/runs/{typed}", headers=AUTH).json()["summary"]["source"] == {
        "kind": "typed"
    }


def test_idea_received_on_the_event_stream(client: TestClient, folder: Path) -> None:
    client.post("/ideas/poll", headers=AUTH)
    write_folder(folder, [row(1), row(2)])
    client.post("/ideas/poll", headers=AUTH)
    with client.stream("GET", "/events", headers=AUTH, params={"until_seq": 1}) as resp:
        got = parse_sse(resp.read().decode())
    assert [e["event"] for e in got] == ["idea_received"]
    assert got[0]["data"]["data"] == {"idea_id": "idea-002", "title": "Gadget idea-002"}


def test_poll_when_busy_is_409(client: TestClient, engine: Engine) -> None:
    from datetime import UTC, datetime, timedelta

    key = engine.ideas.source.key  # type: ignore[union-attr]
    now = datetime.now(UTC)
    engine.record.take_poll_lease(key, "other", now, now + timedelta(minutes=5))
    resp = client.post("/ideas/poll", headers=AUTH)
    assert resp.status_code == 409
    assert resp.json() == {"detail": {"error": "poll busy"}}


def test_off_without_a_source(tmp_settings: Settings) -> None:
    engine = Engine(tmp_settings)
    try:
        client = TestClient(_app(engine, interval=0.01))
        with client:
            time.sleep(0.1)
            body = client.get("/ideas", headers=AUTH).json()
            assert body["enabled"] is False
            assert body["source"] is None
            assert body["ideas"] == []
            assert body["last_poll_at"] is None
            assert client.post("/ideas/poll", headers=AUTH).status_code == 409
            assert client.post("/ideas/idea-001/start", headers=AUTH).status_code == 404
    finally:
        engine.close()


def _wait(predicate: Any, what: str) -> None:
    deadline = time.monotonic() + WAIT
    while not predicate():
        assert time.monotonic() < deadline, f"timed out: {what}"
        time.sleep(0.02)


def test_the_poller_polls_survives_a_failure_and_stops(tmp_settings: Settings) -> None:
    fake = FakeGitHub()
    fake.commit([row(1)])
    fail = {"on": True}
    fake.override = lambda r: httpx.Response(500, text=TOKEN) if fail["on"] else None
    source = ideas.GitHubIdeasSource(REPO, TOKEN, transport=fake.transport())
    engine = Engine(
        dataclasses.replace(tmp_settings, ideas=IdeasSettings(repo=REPO)), ideas_source=source
    )
    try:
        client = TestClient(_app(engine, interval=0.05))
        with client:
            _wait(lambda: engine.ideas.status()["last_error"] is not None, "a failed poll")
            body = client.get("/ideas", headers=AUTH).json()
            assert body["source"] == f"github:{REPO}"
            assert "500" in body["last_error"]
            assert TOKEN not in str(body)
            fail["on"] = False
            # A good poll sets the baseline (in `_pull`) and then clears `last_error` in a
            # second write: wait for both, or a read in between sees the old error.
            _wait(
                lambda: (
                    engine.ideas.status()["baseline"] is not None
                    and engine.ideas.status()["last_error"] is None
                ),
                "a good poll",
            )
        stopped_at = len(fake.requests)
        time.sleep(0.3)
        assert len(fake.requests) == stopped_at  # no poll after shutdown
    finally:
        engine.close()


def test_cli_ideas_poll_and_start(tmp_settings: Settings, folder: Path) -> None:
    extra = {"FACTORY_IDEAS_DIR": str(folder)}
    data = tmp_settings.data_dir
    done = run_factory(["ideas"], data, extra)
    assert done.returncode == 0, done.stderr
    assert "on" in done.stdout
    done = run_factory(["ideas", "poll"], data, extra)
    assert done.returncode == 0, done.stderr
    assert "idea-001" in done.stdout  # the baseline
    write_folder(folder, [row(1), row(2)])
    done = run_factory(["ideas", "poll"], data, extra)
    assert done.returncode == 0, done.stderr
    assert "idea-002 pulled" in done.stdout
    done = run_factory(["ideas", "start", "idea-002"], data, extra)
    assert done.returncode == 0, done.stderr
    run_id = run_id_of(done.stdout)
    assert "waiting for spec approval" in done.stdout
    done = run_factory(["ideas", "start", "idea-002"], data, extra)
    assert done.returncode == 3
    done = run_factory(["ideas", "start", "idea-077"], data, extra)
    assert done.returncode == 3
    done = run_factory(["ideas"], data, extra)
    assert f"idea-002 pulled {run_id}" in done.stdout


def test_cli_ideas_off(tmp_settings: Settings) -> None:
    done = run_factory(["ideas"], tmp_settings.data_dir)
    assert done.returncode == 0
    assert "off" in done.stdout
    done = run_factory(["ideas", "poll"], tmp_settings.data_dir)
    assert done.returncode == 3
