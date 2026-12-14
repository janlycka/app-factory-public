"""C3: the approvals through the local API, with the real engine and record behind it.
`POST /runs` starts a run in the background; `GET /runs/{id}` shows the pending payload;
`POST /runs/{id}/answer` answers both kinds; 409 when the run waits on the other kind; 422
for an invalid answer, naming fields only."""

import time
from collections.abc import Iterator
from typing import Any

import pytest
from fastapi.testclient import TestClient

from app_factory import api, graph
from app_factory.config import Settings
from app_factory.runner import Engine

TOKEN = "c3-test-token"
AUTH = {"Authorization": f"Bearer {TOKEN}"}
WAIT_SECONDS = 30.0
CANARY = "CANARY-c3-rejected-input-7f3a"


@pytest.fixture
def engine(tmp_settings: Settings) -> Iterator[Engine]:
    eng = Engine(tmp_settings)
    yield eng
    eng.close()  # joins the background threads


@pytest.fixture
def client(engine: Engine) -> TestClient:
    app = api.create_app(engine, engine.record, TOKEN, graph.graph_description(), poll_seconds=0.05)
    return TestClient(app)


def _view(client: TestClient, run_id: str) -> dict[str, Any]:
    resp = client.get(f"/runs/{run_id}", headers=AUTH)
    assert resp.status_code == 200
    return resp.json()


def _wait(client: TestClient, run_id: str, *, waiting_for: str | None = None) -> dict[str, Any]:
    """Poll until the run waits on `waiting_for`, or (None) until it has finished."""
    deadline = time.monotonic() + WAIT_SECONDS
    while True:
        view = _view(client, run_id)
        status = view["summary"]["status"]
        # The checkpoint shows the interrupt a moment before the runner records `waiting`.
        if waiting_for is not None and view["waiting_for"] == waiting_for and status == "waiting":
            return view
        if waiting_for is None and status in ("delivered", "stopped"):
            return view
        assert time.monotonic() < deadline, f"timed out: status {status}"
        time.sleep(0.05)


def _answer(client: TestClient, run_id: str, kind: str, answer: dict[str, Any]) -> Any:
    return client.post(
        f"/runs/{run_id}/answer", headers=AUTH, json={"kind": kind, "answer": answer}
    )


def _start(client: TestClient) -> str:
    resp = client.post("/runs", headers=AUTH, json={"idea": "a todo app"})
    assert resp.status_code == 202
    return resp.json()["run_id"]


def test_approve_spec_then_correct_result_delivers_with_a_proposed_rule(
    client: TestClient, engine: Engine
) -> None:
    run_id = _start(client)
    view = _wait(client, run_id, waiting_for="spec")
    pending = view["pending"]
    assert pending is not None
    assert pending["kind"] == "spec"
    assert pending["spec"]["text"]
    assert pending["questions"] == ["Who uses it?"]

    # the run waits on the spec, not the result
    resp = _answer(client, run_id, "result", {"decision": "accept"})
    assert resp.status_code == 409
    assert _view(client, run_id)["waiting_for"] == "spec"

    # an invalid spec answer: 422, fields named, the rejected input never echoed
    resp = _answer(client, run_id, "spec", {"decision": CANARY})
    assert resp.status_code == 422
    assert resp.json()["detail"]["fields"] == ["decision"]
    assert CANARY not in resp.text
    assert _view(client, run_id)["waiting_for"] == "spec"

    resp = _answer(client, run_id, "spec", {"decision": "approve", "answers": {}})
    assert resp.status_code == 202
    view = _wait(client, run_id, waiting_for="result")
    assert view["pending"]["kind"] == "result"
    assert "findings" in view["pending"]

    # now the spec is answered: a second spec answer is refused
    assert _answer(client, run_id, "spec", {"decision": "approve"}).status_code == 409
    # correct without a reason: 422 naming `reason`, the correction not echoed
    resp = _answer(client, run_id, "result", {"decision": "correct", "correction": CANARY})
    assert resp.status_code == 422
    assert resp.json()["detail"]["fields"] == ["reason"]
    assert CANARY not in resp.text

    resp = _answer(
        client,
        run_id,
        "result",
        {"decision": "correct", "correction": "Add a heading", "reason": "No title"},
    )
    assert resp.status_code == 202
    view = _wait(client, run_id)
    assert view["summary"]["status"] == "delivered"
    assert view["waiting_for"] is None
    ok = [(s["stage"], s["outcome"]) for s in view["stages"]]
    assert ("learn", "ok") in ok
    assert ok[-1] == ("deliver", "ok")

    for t in engine.threads:
        t.join(timeout=WAIT_SECONDS)
    values = engine.state(run_id).values
    assert values["proposed_rule"]["status"] == "proposed"
    assert values["result_decision"]["decision"] == "correct"
    assert values["result_decision"]["by"] == api.ANSWER_BY
    assert engine.record.has_approval(run_id, "spec", "approve")
    assert engine.record.has_approval(run_id, "result", "correct")

    # a finished run waits on nothing
    assert _answer(client, run_id, "result", {"decision": "accept"}).status_code == 409


def test_rejected_spec_stops_the_run(client: TestClient, engine: Engine) -> None:
    run_id = _start(client)
    _wait(client, run_id, waiting_for="spec")
    assert _answer(client, run_id, "spec", {"decision": "reject"}).status_code == 202
    view = _wait(client, run_id)
    assert view["summary"]["status"] == "stopped"
    assert view["summary"]["stop_reason"] == "spec-rejected"
    assert "build" not in {s["stage"] for s in view["stages"]}
    assert engine.record.has_approval(run_id, "spec", "reject")


def test_unknown_run_is_404(client: TestClient) -> None:
    assert client.get("/runs/r-20261204-000000", headers=AUTH).status_code == 404
    resp = _answer(client, "r-20261204-000000", "spec", {"decision": "approve"})
    assert resp.status_code == 404
