"""C4: the API streams the event record. `GET /events` yields the events of ADR-002 section
5 in `seq` order, with `id:` = seq, `event:` = type and data that parses as `types.Event`
and holds no content (a canary idea never appears); `after=` and `Last-Event-ID` resume
with no gap and no repeat; a run started by the CLI in another process appears too."""

import time
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient

from app_factory import api, graph, types
from app_factory.config import Settings
from app_factory.runner import Engine
from fakes_api import parse_sse
from proc import run_factory, run_id_of

TOKEN = "c4-test-token"
AUTH = {"Authorization": f"Bearer {TOKEN}"}
WAIT_SECONDS = 30.0
CANARY = "CANARY-c4-idea-text-5e1b a todo app"


@pytest.fixture
def engine(tmp_settings: Settings) -> Iterator[Engine]:
    eng = Engine(tmp_settings)
    yield eng
    eng.close()


@pytest.fixture
def client(engine: Engine) -> TestClient:
    app = api.create_app(engine, engine.record, TOKEN, graph.graph_description(), poll_seconds=0.05)
    return TestClient(app)


def _stream_raw(client: TestClient, **kwargs: Any) -> str:
    headers = {**AUTH, **kwargs.pop("headers", {})}
    with client.stream("GET", "/events", headers=headers, **kwargs) as resp:
        assert resp.status_code == 200
        assert resp.headers["content-type"].startswith("text/event-stream")
        return resp.read().decode()


def _stream(client: TestClient, **kwargs: Any) -> list[dict[str, Any]]:
    return parse_sse(_stream_raw(client, **kwargs))


def _seqs(events: list[dict[str, Any]]) -> list[int]:
    return [int(e["id"]) for e in events]


def _wait_status(engine: Engine, run_id: str, statuses: tuple[str, ...]) -> None:
    deadline = time.monotonic() + WAIT_SECONDS
    while True:
        summary = engine.record.run(run_id)
        assert summary is not None
        if summary.status in statuses:
            return
        assert time.monotonic() < deadline, f"timed out: status {summary.status}"
        time.sleep(0.05)


def _delivered_api_run(client: TestClient, engine: Engine) -> str:
    """A run started and answered through the API with the canary idea, finished."""
    resp = client.post("/runs", headers=AUTH, json={"idea": CANARY})
    assert resp.status_code == 202
    run_id = resp.json()["run_id"]
    for kind, decision in (("spec", "approve"), ("result", "accept")):
        deadline = time.monotonic() + WAIT_SECONDS
        while client.get(f"/runs/{run_id}", headers=AUTH).json()["waiting_for"] != kind:
            assert time.monotonic() < deadline, f"timed out waiting for {kind}"
            time.sleep(0.05)
        answer = {"kind": kind, "answer": {"decision": decision}}
        assert client.post(f"/runs/{run_id}/answer", headers=AUTH, json=answer).status_code == 202
    _wait_status(engine, run_id, ("delivered",))
    for t in engine.threads:
        t.join(timeout=WAIT_SECONDS)
    return run_id


def _check_against_record(got: list[dict[str, Any]], record: list[types.Event]) -> None:
    assert len(got) == len(record)
    for sse, ev in zip(got, record, strict=True):
        assert int(sse["id"]) == ev.seq
        assert sse["event"] == ev.type
        assert len(sse["data_lines"]) == 1  # one line of JSON
        parsed = types.Event.model_validate(sse["data"])
        assert parsed == ev


def test_stream_is_the_record_in_seq_order_without_content(
    client: TestClient, engine: Engine
) -> None:
    run_id = _delivered_api_run(client, engine)
    record = engine.record.events_after(0)
    assert record, "no events recorded"
    last = record[-1].seq

    raw = _stream_raw(client, params={"until_seq": last})
    got = parse_sse(raw)
    _check_against_record(got, record)
    seqs = _seqs(got)
    assert seqs == sorted(set(seqs))

    types_seen = {e["event"] for e in got}
    assert {"run_started", "stage_started", "stage_finished", "waiting_for_approval"} <= (
        types_seen
    )
    assert {"approval_given", "model_call", "run_finished"} <= types_seen
    assert got[-1]["event"] == "run_finished"
    assert got[-1]["data"]["data"] == {"outcome": "delivered"}
    # ADR-013 section 5: `app_changed` events carry the sentinel run id `apps`.
    assert {e["data"]["run_id"] for e in got if e["event"] != "app_changed"} == {run_id}
    assert {e["data"]["run_id"] for e in got if e["event"] == "app_changed"} == {"apps"}

    # no content: the idea text appears in no event, not even in part
    assert "CANARY" not in raw
    assert "5e1b" not in raw


def test_after_and_last_event_id_resume_without_gap_or_repeat(
    client: TestClient, engine: Engine
) -> None:
    _delivered_api_run(client, engine)
    full = _seqs(_stream(client, params={"until_seq": engine.record.events_after(0)[-1].seq}))
    assert len(full) > 4
    last = full[-1]
    cut = full[len(full) // 2]

    first = _stream(client, params={"until_seq": cut})
    assert _seqs(first)[-1] == cut
    rest = _stream(client, params={"after": cut, "until_seq": last})
    assert _seqs(first) + _seqs(rest) == full

    by_header = _stream(client, headers={"Last-Event-ID": str(cut)}, params={"until_seq": last})
    assert _seqs(first) + _seqs(by_header) == full

    # `after` wins over the header
    both = _stream(
        client, headers={"Last-Event-ID": str(cut)}, params={"after": full[0], "until_seq": last}
    )
    assert _seqs(both) == full[1:]


def test_a_run_from_the_cli_in_another_process_appears(
    client: TestClient, engine: Engine, tmp_settings: Settings
) -> None:
    data: Path = tmp_settings.data_dir
    done = run_factory(["run", CANARY, "--auto-approve"], data)
    assert done.returncode == 0, done.stderr
    assert "status delivered" in done.stdout
    run_id = run_id_of(done.stdout)

    # the API process's own record handle sees the other process's writes
    record = engine.record.events_after(0, run_id)
    assert record
    raw = _stream_raw(client, params={"run_id": run_id, "until_seq": record[-1].seq})
    got = parse_sse(raw)
    _check_against_record(got, record)
    assert got[0]["event"] == "run_started"
    assert got[-1]["event"] == "run_finished"
    assert got[-1]["data"]["data"] == {"outcome": "delivered"}
    by = {e["data"]["data"].get("by") for e in got if e["event"] == "approval_given"}
    assert by == {"cli-auto"}
    assert "CANARY" not in raw
