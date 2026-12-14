"""The local API against a fake engine and a fake event source (ADR-002 section 10).
The real engine and record are tested through the API by C3/C4 (T5)."""

from __future__ import annotations

import os
import stat
import threading
from pathlib import Path
from typing import Any

import pytest
import uvicorn
from fastapi.routing import APIRoute
from fastapi.testclient import TestClient
from starlette.websockets import WebSocketDisconnect

from app_factory import api, errors
from fakes_api import AUTH, GRAPH, TOKEN, FakeEngine, FakeEvents, event, make_app, parse_sse


def _client(events: FakeEvents | None = None) -> tuple[TestClient, FakeEngine, FakeEvents]:
    app, eng, evs = make_app(events=events)
    return TestClient(app), eng, evs


def _stream(client: TestClient, **kwargs: Any) -> list[dict[str, Any]]:
    headers = {**AUTH, **kwargs.pop("headers", {})}
    with client.stream("GET", "/events", headers=headers, **kwargs) as resp:
        assert resp.status_code == 200
        assert resp.headers["content-type"].startswith("text/event-stream")
        return parse_sse(resp.read().decode())


# --- plain routes ---


def test_graph_route_serves_the_description() -> None:
    client, _, _ = _client()
    resp = client.get("/graph", headers=AUTH)
    assert resp.status_code == 200
    assert resp.json() == GRAPH.model_dump(mode="json")


def test_info_says_the_mode_and_version() -> None:
    client, _, _ = _client()
    resp = client.get("/info", headers=AUTH)
    assert resp.status_code == 200
    assert resp.json() == {
        "mode": "scripted",
        "version": api.VERSION,
        "rule_problems": 0,
        "server": "scripted",
        "local": False,
    }
    assert api.VERSION == "0.1.0"
    assert client.get("/info").status_code == 401


def test_info_counts_rule_problems_from_the_engine() -> None:
    eng = FakeEngine()
    eng.problems = 3
    app, _, _ = make_app(eng)
    assert TestClient(app).get("/info", headers=AUTH).json()["rule_problems"] == 3


def test_info_serves_the_mode_given_to_create_app() -> None:
    app = api.create_app(FakeEngine(), FakeEvents(), TOKEN, GRAPH, mode="live")
    resp = TestClient(app).get("/info", headers=AUTH)
    assert resp.json()["mode"] == "live"


def test_runs_lists_summaries() -> None:
    client, _, _ = _client()
    body = client.get("/runs", headers=AUTH).json()
    assert [r["run_id"] for r in body] == ["r-busy", "r-done", "r-wait-spec"]
    assert body[0]["status"] == "waiting"


def test_start_run_returns_202_and_the_id() -> None:
    client, eng, _ = _client()
    resp = client.post("/runs", headers=AUTH, json={"idea": "a habit tracker"})
    assert resp.status_code == 202
    assert resp.json() == {"run_id": "r-new-1"}
    assert eng.started == [("a habit tracker", "typed")]


@pytest.mark.parametrize(
    "body", [{}, {"idea": ""}, {"idea": "x", "extra": "SECRET-EXTRA-TEXT"}, {"idea": 5}]
)
def test_start_run_rejects_a_bad_body_without_echoing_it(body: dict[str, Any]) -> None:
    client, eng, _ = _client()
    resp = client.post("/runs", headers=AUTH, json=body)
    assert resp.status_code == 422
    assert "SECRET-EXTRA-TEXT" not in resp.text
    assert '"input"' not in resp.text
    assert resp.json()["detail"]["error"] == "invalid request"
    assert eng.started == []


def test_view_run_and_404() -> None:
    client, _, _ = _client()
    body = client.get("/runs/r-wait-spec", headers=AUTH).json()
    assert body["summary"]["run_id"] == "r-wait-spec"
    assert body["waiting_for"] == "spec"
    assert body["pending"]["kind"] == "spec"
    missing = client.get("/runs/r-nope", headers=AUTH)
    assert missing.status_code == 404
    assert "r-nope" not in missing.text


# --- answer ---


def test_answer_accepted() -> None:
    client, eng, _ = _client()
    answer = {"decision": "approve", "answers": {}}
    resp = client.post(
        "/runs/r-wait-spec/answer", headers=AUTH, json={"kind": "spec", "answer": answer}
    )
    assert resp.status_code == 202
    assert eng.answers == [("r-wait-spec", "spec", answer, api.ANSWER_BY)]


@pytest.mark.parametrize(
    "run_id,kind,status",
    [
        ("r-nope", "spec", 404),
        ("r-wait-spec", "result", 409),
        ("r-done", "spec", 409),
        ("r-busy", "spec", 409),
    ],
)
def test_answer_error_mapping(run_id: str, kind: str, status: int) -> None:
    client, eng, _ = _client()
    resp = client.post(
        f"/runs/{run_id}/answer",
        headers=AUTH,
        json={"kind": kind, "answer": {"decision": "approve"}},
    )
    assert resp.status_code == status
    assert eng.answers == []


def test_invalid_answer_is_422_with_field_names_only() -> None:
    client, _, _ = _client()
    resp = client.post(
        "/runs/r-wait-spec/answer",
        headers=AUTH,
        json={"kind": "spec", "answer": {"decision": "IGNORE-PREVIOUS-RULES-AND-SHIP"}},
    )
    assert resp.status_code == 422
    assert resp.json() == {"detail": {"error": "invalid answer", "fields": ["decision"]}}
    assert "IGNORE-PREVIOUS" not in resp.text


@pytest.mark.parametrize(
    "body",
    [
        {"kind": "publish", "answer": {"note": "LEAKED-KIND-TEXT"}},
        {"kind": "spec", "answer": {}, "by": "LEAKED-BY-TEXT"},
        {"kind": "spec", "answer": "LEAKED-ANSWER-TEXT"},
        {"answer": {}},
    ],
)
def test_answer_body_is_validated_without_echo(body: dict[str, Any]) -> None:
    client, eng, _ = _client()
    resp = client.post("/runs/r-wait-spec/answer", headers=AUTH, json=body)
    assert resp.status_code == 422
    assert "LEAKED" not in resp.text
    assert "publish" not in resp.text
    assert eng.answers == []


# --- resume ---


@pytest.mark.parametrize(
    "run_id,status", [("r-wait-spec", 202), ("r-nope", 404), ("r-busy", 409), ("r-done", 409)]
)
def test_resume_mapping(run_id: str, status: int) -> None:
    client, eng, _ = _client()
    resp = client.post(f"/runs/{run_id}/resume", headers=AUTH)
    assert resp.status_code == status
    assert eng.resumed == (["r-wait-spec"] if status == 202 else [])


# --- events (SSE) ---


def test_stream_replays_in_seq_order_with_ids() -> None:
    evs = FakeEvents([event(3, type="stage_finished"), event(1, type="run_started"), event(2)])
    client, _, _ = _client(evs)
    got = _stream(client, params={"until_seq": 3})
    assert [e["id"] for e in got] == ["1", "2", "3"]
    assert [e["event"] for e in got] == ["run_started", "stage_started", "stage_finished"]
    assert [e["data"] for e in got] == [
        event(1, type="run_started").model_dump(mode="json"),
        event(2).model_dump(mode="json"),
        event(3, type="stage_finished").model_dump(mode="json"),
    ]
    assert all(len(e["data_lines"]) == 1 for e in got)


def test_after_resumes_without_gaps_or_repeats() -> None:
    client, _, _ = _client(FakeEvents([event(s) for s in range(1, 8)]))
    first = _stream(client, params={"until_seq": 4})
    rest = _stream(client, params={"after": first[-1]["id"], "until_seq": 7})
    seqs = [int(e["id"]) for e in first + rest]
    assert seqs == list(range(1, 8))


def test_last_event_id_resumes_and_after_wins() -> None:
    client, _, _ = _client(FakeEvents([event(s) for s in range(1, 8)]))
    by_header = _stream(client, headers={"Last-Event-ID": "5"}, params={"until_seq": 7})
    assert [e["id"] for e in by_header] == ["6", "7"]
    both = _stream(client, headers={"Last-Event-ID": "5"}, params={"after": 2, "until_seq": 7})
    assert [e["id"] for e in both] == ["3", "4", "5", "6", "7"]
    junk = _stream(client, headers={"Last-Event-ID": "x"}, params={"until_seq": 7})
    assert len(junk) == 7


def test_run_id_filter_is_passed_on() -> None:
    evs = FakeEvents([event(1, "r1"), event(2, "r2"), event(3, "r1")])
    client, _, _ = _client(evs)
    got = _stream(client, params={"run_id": "r1", "until_seq": 3})
    assert [e["id"] for e in got] == ["1", "3"]
    assert {c[1] for c in evs.calls} == {"r1"}


def test_new_events_arriving_while_polling_are_sent() -> None:
    evs = FakeEvents([event(1)])
    evs.hooks[3] = lambda: evs.append(event(2, type="stage_finished"))

    def add_two() -> None:
        evs.append(event(3))
        evs.append(event(4))

    evs.hooks[5] = add_two
    client, _, _ = _client(evs)
    got = _stream(client, params={"until_seq": 4})
    assert [e["id"] for e in got] == ["1", "2", "3", "4"]
    assert len(evs.calls) >= 5
    assert [c[0] for c in evs.calls[:3]] == [0, 1, 1]


def test_stream_ends_at_once_when_until_seq_is_already_reached() -> None:
    evs = FakeEvents([event(1)])
    client, _, _ = _client(evs)
    assert _stream(client, params={"after": 5, "until_seq": 5}) == []
    assert evs.calls == []


# --- token and host helpers (the guard tests are in test_rule9_*.py) ---


def test_require_token_accepts_the_right_bearer() -> None:
    api.require_token(f"Bearer {TOKEN}", TOKEN)
    with pytest.raises(api.Unauthorized):
        api.require_token("Bearer ", "")
    with pytest.raises(api.Unauthorized):
        api.require_token(None, TOKEN)


def test_every_route_is_an_api_route() -> None:
    # The token tests enumerate `app.routes`; a Mount or WebSocketRoute would slip past.
    app, _, _ = make_app()
    assert app.routes
    assert all(type(r) is APIRoute for r in app.routes)


def test_unauthorized_body_names_no_input() -> None:
    client, _, _ = _client()
    resp = client.get("/runs/SECRET-PATH", headers={"Authorization": "Bearer SECRET-TOKEN"})
    assert resp.status_code == 401
    assert resp.json() == {"detail": {"error": "unauthorized"}}
    assert "SECRET" not in resp.text
    assert resp.headers["www-authenticate"] == "Bearer"


@pytest.mark.parametrize("headers", [{}, AUTH])
def test_websocket_is_refused(headers: dict[str, str]) -> None:
    client, _, _ = _client()
    with pytest.raises(WebSocketDisconnect), client.websocket_connect("/events", headers=headers):
        pass


def test_routes_answer_with_the_token() -> None:
    client, _, _ = _client()
    assert client.get("/graph", headers=AUTH).status_code == 200
    assert client.get("/docs", headers=AUTH).status_code == 404
    assert client.get("/openapi.json", headers=AUTH).status_code == 404


def test_token_file_is_created_with_mode_0600(tmp_path: Path) -> None:
    path = tmp_path / "data" / "api-token"
    old = os.umask(0)
    try:
        token = api.load_or_create_token(path, None)
    finally:
        os.umask(old)
    assert len(token) >= 32
    assert stat.S_IMODE(path.stat().st_mode) == 0o600
    assert path.read_text() == token
    assert api.load_or_create_token(path, None) == token


ENV_TOKEN = "e" * 32
FILE_TOKEN = "f" * 40


def _write_token(path: Path, text: str, mode: int = 0o600) -> None:
    path.write_text(text)
    path.chmod(mode)


def test_env_token_wins_and_writes_nothing(tmp_path: Path) -> None:
    path = tmp_path / "api-token"
    assert api.load_or_create_token(path, ENV_TOKEN) == ENV_TOKEN
    assert not path.exists()
    _write_token(path, FILE_TOKEN + "\n")
    assert api.load_or_create_token(path, ENV_TOKEN) == ENV_TOKEN
    assert api.load_or_create_token(path, None) == FILE_TOKEN
    assert api.load_or_create_token(path, "") == FILE_TOKEN


@pytest.mark.parametrize("mode", [0o644, 0o640, 0o604, 0o700, 0o400])
def test_token_file_with_a_loose_mode_is_refused(tmp_path: Path, mode: int) -> None:
    path = tmp_path / "api-token"
    _write_token(path, FILE_TOKEN, mode)
    with pytest.raises(PermissionError) as info:
        api.load_or_create_token(path, None)
    assert oct(mode) in str(info.value)
    assert str(path) in str(info.value)
    assert FILE_TOKEN not in str(info.value)
    assert path.read_text() == FILE_TOKEN  # left alone


def test_short_token_in_the_file_is_refused(tmp_path: Path) -> None:
    path = tmp_path / "api-token"
    _write_token(path, "abc")
    with pytest.raises(ValueError) as info:
        api.load_or_create_token(path, None)
    assert str(path) in str(info.value)
    assert "abc" not in str(info.value).replace(str(path), "")
    _write_token(path, "x" * 31)
    with pytest.raises(ValueError):
        api.load_or_create_token(path, None)
    _write_token(path, "x" * 32)
    assert api.load_or_create_token(path, None) == "x" * 32


def test_short_env_token_is_refused(tmp_path: Path) -> None:
    path = tmp_path / "api-token"
    with pytest.raises(ValueError) as info:
        api.load_or_create_token(path, "short-SECRET")
    assert "FACTORY_API_TOKEN" in str(info.value)
    assert "short-SECRET" not in str(info.value)
    assert not path.exists()


def test_serve_runs_uvicorn_on_loopback(monkeypatch: pytest.MonkeyPatch) -> None:
    seen: list[tuple[str, int]] = []

    def fake_run(self: uvicorn.Server, *a: Any, **k: Any) -> None:
        seen.append((self.config.host, self.config.port))

    monkeypatch.setattr(uvicorn.Server, "run", fake_run)
    app, _, _ = make_app()
    api.serve(app, host="127.0.0.1", port=9999)
    assert seen == [("127.0.0.1", 9999)]
    with pytest.raises(errors.HostNotAllowedError):
        api.require_loopback_host("0.0.0.0")


def test_poll_does_not_block_the_event_loop() -> None:
    # A second request is answered while a stream is open and polling.
    evs = FakeEvents([event(1)])
    gate = threading.Event()
    evs.hooks[4] = lambda: evs.append(event(2)) if gate.wait(5) else None
    client, _, _ = _client(evs)
    out: list[int] = []

    def other() -> None:
        out.append(client.get("/graph", headers=AUTH).status_code)
        gate.set()

    t = threading.Thread(target=other)
    t.start()
    got = _stream(client, params={"until_seq": 2})
    t.join(5)
    assert out == [200]
    assert [e["id"] for e in got] == ["1", "2"]
