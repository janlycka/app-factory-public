"""Spike B (throwaway): the SSE events server's token check, order and resume."""

import json
import sys
from pathlib import Path
from typing import Any

from fastapi.testclient import TestClient

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from spikes.b_events.server import RUN_PATH, create_app, fake_events

TOKEN = "test-token"
AUTH = {"Authorization": f"Bearer {TOKEN}"}


def _client() -> TestClient:
    return TestClient(create_app(TOKEN, delay_s=0.0))


def _parse_sse(body: str) -> list[dict[str, Any]]:
    """Minimal SSE parse: one dict per event with its id, event and decoded data."""
    out: list[dict[str, Any]] = []
    for block in body.replace("\r\n", "\n").split("\n\n"):
        fields: dict[str, Any] = {}
        data: list[str] = []
        for line in block.split("\n"):
            if not line or line.startswith(":"):
                continue
            name, _, value = line.partition(":")
            value = value.removeprefix(" ")
            if name == "data":
                data.append(value)
            else:
                fields[name] = value
        if data:
            fields["data"] = json.loads("\n".join(data))
            out.append(fields)
    return out


def _events(client: TestClient, **kwargs: Any) -> list[dict[str, Any]]:
    with client.stream("GET", "/events", **kwargs) as resp:
        assert resp.status_code == 200
        assert resp.headers["content-type"].startswith("text/event-stream")
        return _parse_sse(resp.read().decode())


def test_routes_need_the_token() -> None:
    client = _client()
    for path in ("/graph", "/events"):
        assert client.get(path).status_code == 401
        wrong = {"Authorization": "Bearer nope"}
        assert client.get(path, headers=wrong).status_code == 401
        assert client.get(path, headers={"Authorization": TOKEN}).status_code == 401


def test_graph_has_fix_loop_and_two_approvals() -> None:
    body = _client().get("/graph", headers=AUTH).json()
    assert {"from": "review", "to": "build", "kind": "fix"} in body["edges"]
    assert sum(1 for n in body["nodes"] if n["kind"] == "approval") == 2


def test_stream_yields_all_events_in_order() -> None:
    events = _events(_client(), headers=AUTH)
    seqs = [e["data"]["seq"] for e in events]
    assert seqs == list(range(1, 2 * len(RUN_PATH) + 1))
    assert [e["id"] for e in events] == [str(s) for s in seqs]
    started = [e["data"]["stage"] for e in events if e["event"] == "stage_started"]
    assert started == RUN_PATH
    assert [e["data"] for e in events] == fake_events()


def test_after_query_resumes() -> None:
    events = _events(_client(), headers=AUTH, params={"after": 5})
    assert [e["data"]["seq"] for e in events][:2] == [6, 7]
    assert len(events) == 2 * len(RUN_PATH) - 5


def test_last_event_id_resumes() -> None:
    events = _events(_client(), headers={**AUTH, "Last-Event-ID": "20"})
    assert [e["data"]["seq"] for e in events] == [21, 22]
