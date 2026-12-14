"""A stub OpenAI-compatible chat server for M2's offline tests (ADR-004, M2 criteria).

`reply_for(body)` answers one `/chat/completions` request body: when tools are bound, one
call to the first tool with canned arguments for the engine's schemas (`ShapeReply`,
`ReviewReply` with no findings, `RuleDraft`, `OverviewReply`), else the text "OK". The
built-in builder (its tools bound) first writes `index.html`, then finishes with a summary.
Token usage is always there; `cost` is added when asked (OpenRouter's usage accounting).

`handler(...)` makes an `httpx.MockTransport` handler from it (OpenRouter is only ever
reached that way: no network). `StubServer` serves the same answers over real HTTP on
127.0.0.1 (uvicorn in a thread, an ephemeral port), standing in for a local model; it
records every request's path, headers and body. Use it as a context manager: the server
stops on exit.
"""

from __future__ import annotations

import asyncio
import json
import socket
import threading
import time
from collections.abc import Callable
from dataclasses import dataclass, field
from typing import Any

import httpx
import uvicorn
from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse

from app_factory.scenarios_spec import HAPPY_OVERVIEW

ARGS: dict[str, dict[str, Any]] = {
    "ShapeReply": {
        "title": "Stub app",
        "said": ["a small app"],
        "implied": [],
        "gaps": [],
        "text": "A one-page web app.",
        "questions": ["Who uses it?"],
    },
    "ReviewReply": {"findings": []},
    "RuleDraft": {"principle": "Say what the page is for.", "scope": "wording"},
    "OverviewReply": HAPPY_OVERVIEW,  # M22 (ADR-025)
}


STUB_PAGE = (
    "<!DOCTYPE html><html><head><title>Stub</title></head><body><h1>Stub app</h1></body></html>"
)


def _builder_reply(body: dict[str, Any]) -> tuple[dict[str, Any], str]:
    """The built-in builder's turn: first `write_file` of a small page, then (once a tool
    result is in the history) a final text with an `Assumptions:` list."""
    if any(m.get("role") == "tool" for m in body.get("messages") or []):
        text = "Wrote index.html.\nAssumptions:\n- one page is enough"
        return {"role": "assistant", "content": text}, "stop"
    args = {"path": "index.html", "content": STUB_PAGE}
    call = {
        "id": "call_stub_1",
        "type": "function",
        "function": {"name": "write_file", "arguments": json.dumps(args)},
    }
    return {"role": "assistant", "content": None, "tool_calls": [call]}, "tool_calls"


def reply_for(body: dict[str, Any], *, cost: float | None = None) -> dict[str, Any]:
    tools = body.get("tools") or []
    message: dict[str, Any] = {"role": "assistant", "content": "OK"}
    finish = "stop"
    names = {t["function"]["name"] for t in tools}
    if "write_file" in names:
        message, finish = _builder_reply(body)
    elif tools:
        name = tools[0]["function"]["name"]
        message = {
            "role": "assistant",
            "content": None,
            "tool_calls": [
                {
                    "id": "call_stub_1",
                    "type": "function",
                    "function": {"name": name, "arguments": json.dumps(ARGS.get(name, {}))},
                }
            ],
        }
        finish = "tool_calls"
    usage: dict[str, Any] = {"prompt_tokens": 10, "completion_tokens": 5, "total_tokens": 15}
    if cost is not None:
        usage["cost"] = cost
    return {
        "id": "chatcmpl-stub",
        "object": "chat.completion",
        "created": 0,
        "model": body.get("model", ""),
        "choices": [{"index": 0, "message": message, "finish_reason": finish}],
        "usage": usage,
    }


@dataclass
class Seen:
    url: str
    headers: dict[str, str]
    body: dict[str, Any]


@dataclass
class Recorder:
    seen: list[Seen] = field(default_factory=list)
    lock: threading.Lock = field(default_factory=threading.Lock)

    def add(self, url: str, headers: dict[str, str], body: dict[str, Any]) -> None:
        with self.lock:
            self.seen.append(Seen(url, {k.lower(): v for k, v in headers.items()}, body))

    @property
    def authorizations(self) -> list[str]:
        with self.lock:
            return [s.headers.get("authorization", "") for s in self.seen]


def handler(
    recorder: Recorder, *, cost: float | None = None, status: int = 200
) -> Callable[[httpx.Request], httpx.Response]:
    """An `httpx.MockTransport` handler: records the request, answers like the stub."""

    def handle(request: httpx.Request) -> httpx.Response:
        body = json.loads(request.content or b"{}")
        recorder.add(str(request.url), dict(request.headers), body)
        if status != 200:
            return httpx.Response(status, json={"error": {"message": "no", "code": status}})
        return httpx.Response(200, json=reply_for(body, cost=cost))

    return handle


def mock_transport(
    recorder: Recorder, *, cost: float | None = None, status: int = 200
) -> httpx.MockTransport:
    return httpx.MockTransport(handler(recorder, cost=cost, status=status))


class StubServer:
    """The stub over real HTTP on 127.0.0.1. `url` is its base URL (`.../v1`).

    `statuses` are answered first, one per request (e.g. `[503]`: one 503, then `status`);
    `delay` seconds pass before every answer (a slow server)."""

    def __init__(
        self, *, status: int = 200, statuses: list[int] | None = None, delay: float = 0.0
    ) -> None:
        self.recorder = Recorder()
        self.status = status
        self.statuses = list(statuses or [])
        self.delay = delay
        app = FastAPI()

        @app.post("/v1/chat/completions")
        async def complete(request: Request) -> JSONResponse:
            body = await request.json()
            self.recorder.add(str(request.url), dict(request.headers), body)
            if self.delay:
                await asyncio.sleep(self.delay)
            status = self.statuses.pop(0) if self.statuses else self.status
            if status != 200:
                return JSONResponse({"error": {"message": "no"}}, status_code=status)
            return JSONResponse(reply_for(body))

        self._sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        self._sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        self._sock.bind(("127.0.0.1", 0))
        self.port = self._sock.getsockname()[1]
        self.url = f"http://127.0.0.1:{self.port}/v1"
        self._server = uvicorn.Server(
            uvicorn.Config(app, log_level="warning", lifespan="off", timeout_graceful_shutdown=1)
        )
        self._thread = threading.Thread(
            target=self._server.run, kwargs={"sockets": [self._sock]}, daemon=True
        )

    @property
    def seen(self) -> list[Seen]:
        with self.recorder.lock:
            return list(self.recorder.seen)

    def __enter__(self) -> StubServer:
        self._thread.start()
        deadline = time.monotonic() + 10
        while not self._server.started:
            if time.monotonic() > deadline or not self._thread.is_alive():
                raise RuntimeError("the stub server did not start")
            time.sleep(0.01)
        return self

    def __exit__(self, *exc: object) -> None:
        self._server.should_exit = True
        self._thread.join(timeout=10)
        self._sock.close()
