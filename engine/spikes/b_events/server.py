"""Spike B (throwaway): a local API that streams a fake run's events over SSE.

Run:  cd engine && SPIKE_B_TOKEN=secret uv run python spikes/b_events/server.py
Binds 127.0.0.1 only. Every route needs `Authorization: Bearer <token>`.

Uses FastAPI's built-in SSE (`fastapi.sse.EventSourceResponse` + `ServerSentEvent`,
present in FastAPI 0.165.1): the path operation yields events and FastAPI encodes them,
adding a `: ping` keep-alive comment every 15 s when idle.
"""

from __future__ import annotations

import asyncio
import os
import secrets
from collections.abc import AsyncIterator
from datetime import UTC, datetime, timedelta
from typing import Annotated, Any

from fastapi import Depends, FastAPI, Header, HTTPException, Query
from fastapi.sse import EventSourceResponse, ServerSentEvent

HOST = "127.0.0.1"
PORT = 8765

# The fixed graph: id, label, kind ("stage" or "approval").
NODES: list[dict[str, str]] = [
    {"id": "shape", "label": "Shape", "kind": "stage"},
    {"id": "approve_spec", "label": "Approve spec", "kind": "approval"},
    {"id": "plan", "label": "Plan", "kind": "stage"},
    {"id": "build", "label": "Build", "kind": "stage"},
    {"id": "checks", "label": "Checks", "kind": "stage"},
    {"id": "review", "label": "Review", "kind": "stage"},
    {"id": "approve_result", "label": "Approve result", "kind": "approval"},
    {"id": "deliver", "label": "Deliver", "kind": "stage"},
]
EDGES: list[dict[str, str]] = [
    {"from": "shape", "to": "approve_spec", "kind": "next"},
    {"from": "approve_spec", "to": "plan", "kind": "next"},
    {"from": "plan", "to": "build", "kind": "next"},
    {"from": "build", "to": "checks", "kind": "next"},
    {"from": "checks", "to": "review", "kind": "next"},
    {"from": "review", "to": "build", "kind": "fix"},
    {"from": "review", "to": "approve_result", "kind": "next"},
    {"from": "approve_result", "to": "deliver", "kind": "next"},
]

# The fake run's path through the graph, including one fix round.
RUN_PATH: list[str] = [
    "shape",
    "approve_spec",
    "plan",
    "build",
    "checks",
    "review",
    "build",
    "checks",
    "review",
    "approve_result",
    "deliver",
]

_COST_PER_STAGE: dict[str, float] = {"shape": 0.02, "plan": 0.05, "build": 0.40, "review": 0.08}


def fake_events(run_id: str = "r1") -> list[dict[str, Any]]:
    """The whole fake run as a list of event records, seq starting at 1."""
    start = datetime(2026, 12, 4, 20, 0, 0, tzinfo=UTC)
    events: list[dict[str, Any]] = []
    seq = 0
    for i, stage in enumerate(RUN_PATH):
        for typ in ("stage_started", "stage_finished"):
            seq += 1
            cost = _COST_PER_STAGE.get(stage, 0.0) if typ == "stage_finished" else 0.0
            events.append(
                {
                    "seq": seq,
                    "run_id": run_id,
                    "type": typ,
                    "stage": stage,
                    "at": (start + timedelta(seconds=10 * i + (typ == "stage_finished")))
                    .isoformat()
                    .replace("+00:00", "Z"),
                    "cost_usd": cost,
                }
            )
    return events


def create_app(token: str, delay_s: float = 0.0) -> FastAPI:
    """Build the app. `delay_s` is the pause between events (0 in tests)."""

    def require_token(authorization: Annotated[str | None, Header()] = None) -> None:
        expected = f"Bearer {token}"
        if authorization is None or not secrets.compare_digest(
            authorization.encode(), expected.encode()
        ):
            raise HTTPException(
                status_code=401,
                detail="missing or wrong token",
                headers={"WWW-Authenticate": "Bearer"},
            )

    app = FastAPI(title="Spike B events", dependencies=[Depends(require_token)])

    @app.get("/graph")
    def graph() -> dict[str, Any]:
        return {"nodes": NODES, "edges": EDGES}

    @app.get("/events", response_class=EventSourceResponse)
    async def events(
        after: Annotated[int | None, Query(ge=0)] = None,
        last_event_id: Annotated[str | None, Header()] = None,
    ) -> AsyncIterator[ServerSentEvent]:
        # Resume point: ?after= wins over Last-Event-ID; both mean "send seq > n".
        start_after = 0
        if after is not None:
            start_after = after
        elif last_event_id is not None and last_event_id.isdigit():
            start_after = int(last_event_id)
        for ev in fake_events():
            if ev["seq"] <= start_after:
                continue
            if delay_s:
                await asyncio.sleep(delay_s)
            yield ServerSentEvent(data=ev, event=ev["type"], id=str(ev["seq"]))

    return app


def main() -> None:
    import uvicorn

    token = os.environ.get("SPIKE_B_TOKEN") or secrets.token_urlsafe(24)
    if "SPIKE_B_TOKEN" not in os.environ:
        print(f"token: {token}", flush=True)
    delay = float(os.environ.get("SPIKE_B_DELAY", "1.0"))
    uvicorn.run(create_app(token, delay), host=HOST, port=PORT, log_level="warning")


if __name__ == "__main__":
    main()
