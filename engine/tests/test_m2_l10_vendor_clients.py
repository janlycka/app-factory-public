"""L10 (ADR-008 section 3): the Anthropic and OpenAI clients, offline.

Anthropic's SDK sends through `httpx2` (anthropic >= 1), so its fake server is an
`httpx2.MockTransport`; the OpenAI one is the existing `httpx.MockTransport` stub. No
network, no key, no cost.
"""

import json
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import httpx2
import pytest
from langchain_anthropic import ChatAnthropic
from langchain_core.messages import HumanMessage
from langchain_openai import ChatOpenAI

from app_factory import models
from app_factory.builder import BuiltinBuilder
from app_factory.config import ModelServer
from app_factory.errors import (
    HostNotAllowedError,
    ModelRefusedError,
    ModelTransientError,
)
from app_factory.plugs import BuildRequest, LiveReviewer, ReviewRequest
from app_factory.state import ReviewReply, ShapeReply
from app_factory.types import ModelCallRecord
from stub_openai import ARGS, Recorder, mock_transport

ANTHROPIC = "https://api.anthropic.com"
OPENAI = "https://api.openai.com/v1"
ANT_KEY = "sk-ant-test-key"
OAI_KEY = "sk-proj-test-key"
OR_KEY = "sk-or-v1-test-key"
SERVER = ModelServer("anthropic", ANTHROPIC, "claude-opus-5-5", "claude-haiku-5-5")
THINKING = {"type": "thinking", "thinking": "Plan: write the page.", "signature": "sig-abc123"}
SAMPLING = ("temperature", "top_p", "top_k", "thinking", "tool_choice")


class ListSink:
    def __init__(self) -> None:
        self.booked: list[ModelCallRecord] = []

    def budget(self) -> str | None:
        return None

    def book(self, call: ModelCallRecord) -> None:
        self.booked.append(call)


@dataclass
class Fake:
    """A fake Messages API. `status` answers every request with that status; `stop`
    overrides the stop reason; `refuse_images` answers 400 to a request with an image."""

    status: int = 200
    stop: str | None = None
    refuse_images: bool = False
    seen: list[httpx2.Request] = field(default_factory=list)

    def bodies(self) -> list[dict[str, Any]]:
        return [json.loads(r.content) for r in self.seen]

    def __call__(self, request: httpx2.Request) -> httpx2.Response:
        self.seen.append(request)
        body = json.loads(request.content)
        if self.status != 200:
            return httpx2.Response(
                self.status, json={"type": "error", "error": {"type": "x", "message": "no"}}
            )
        if self.refuse_images and _has_image(body):
            return httpx2.Response(
                400, json={"type": "error", "error": {"type": "x", "message": "image"}}
            )
        content, stop = _answer(body)
        return httpx2.Response(
            200,
            json={
                "id": "msg_1",
                "type": "message",
                "role": "assistant",
                "model": body["model"],
                "content": content,
                "stop_reason": self.stop or stop,
                "stop_sequence": None,
                "usage": {"input_tokens": 1000, "output_tokens": 200},
            },
        )


def _has_image(body: dict[str, Any]) -> bool:
    return any(
        isinstance(m["content"], list) and any(b.get("type") == "image" for b in m["content"])
        for m in body["messages"]
    )


def _answer(body: dict[str, Any]) -> tuple[list[dict[str, Any]], str]:
    fmt = (body.get("output_config") or {}).get("format")
    if fmt is not None:
        name = fmt["schema"].get("title", "")
        return [THINKING, {"type": "text", "text": json.dumps(ARGS[name])}], "end_turn"
    if body.get("tools"):
        answered = any(
            isinstance(m["content"], list)
            and any(b.get("type") == "tool_result" for b in m["content"])
            for m in body["messages"]
        )
        if answered:
            return [{"type": "text", "text": "Wrote it.\nAssumptions:\n- one page"}], "end_turn"
        call = {
            "type": "tool_use",
            "id": "toolu_01",
            "name": "write_file",
            "input": {"path": "index.html", "content": "<!DOCTYPE html><h1>Hi</h1>"},
        }
        return [THINKING, call], "tool_use"
    return [{"type": "text", "text": "OK"}], "end_turn"


@pytest.fixture
def env_file(tmp_path: Path) -> Path:
    path = tmp_path / "keys.env"
    path.write_text(
        f"ANTHROPIC_API_KEY={ANT_KEY}\nOPENAI_API_KEY={OAI_KEY}\nOPENROUTER_API_KEY={OR_KEY}\n"
    )
    return path


def _provider(env_file: Path, fake: Fake) -> models.ModelProvider:
    return models.live_provider(SERVER, env_file=env_file, transport=httpx2.MockTransport(fake))


def _anthropic(env_file: Path, fake: Fake, slot: models.ModelSlot = "light") -> ChatAnthropic:
    model = _provider(env_file, fake)("shape", slot)
    assert isinstance(model, ChatAnthropic)
    return model


def _structured(provider: models.ModelProvider, sink: ListSink, **kw: Any) -> ShapeReply:
    return models.invoke_structured(
        provider("shape", "light"),
        ShapeReply,
        kw.get("messages") or [HumanMessage("an idea")],
        seconds=kw.get("seconds", 10),
        what="shape",
        role="shape",
        sink=sink,
    )


# --- the client ---


def test_the_anthropic_client_is_built_as_adr_008_says(env_file: Path) -> None:
    model = _anthropic(env_file, Fake(), "builder")
    assert model.model == "claude-opus-5-5"
    assert model.anthropic_api_url == ANTHROPIC
    assert model.anthropic_api_key.get_secret_value() == ANT_KEY
    assert model.max_retries == 0
    assert model.max_tokens == 16000
    assert model.temperature is None and model.top_p is None and model.top_k is None
    assert model.thinking is None
    assert model.anthropic_proxy is None
    client = model.http_client
    assert isinstance(client, httpx2.Client)
    assert client.follow_redirects is False
    assert client.trust_env is False
    assert isinstance(model.http_async_client, httpx2.AsyncClient)
    assert model.http_async_client.follow_redirects is False
    assert model.http_async_client.trust_env is False
    assert models.base_url_of(model) == ANTHROPIC
    assert models.model_id_of(model) == "claude-opus-5-5"
    assert models.server_of(model) == "anthropic"
    assert models.server_of(_provider(env_file, Fake())("shape", "light")) == "anthropic"


def test_a_proxy_from_the_environment_is_not_used(
    env_file: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("ANTHROPIC_PROXY", "http://127.0.0.1:9")
    monkeypatch.setenv("HTTPS_PROXY", "http://127.0.0.1:9")
    fake = Fake()
    model = _anthropic(env_file, fake)
    assert model.anthropic_proxy is None
    models.invoke_model(
        model, [HumanMessage("hi")], seconds=10, what="t", role="t", sink=ListSink()
    )
    assert len(fake.seen) == 1


def test_a_plain_call_sends_the_key_to_the_messages_api_and_no_sampling(env_file: Path) -> None:
    fake = Fake()
    sink = ListSink()
    reply = models.invoke_model(
        _provider(env_file, fake)("shape", "light"),
        [HumanMessage("hi")],
        seconds=10,
        what="t",
        role="t",
        sink=sink,
    )
    assert reply.content == "OK"
    (request,) = fake.seen
    assert str(request.url) == "https://api.anthropic.com/v1/messages"
    headers = " ".join(request.headers.values())
    assert ANT_KEY in headers
    assert OR_KEY not in headers and OAI_KEY not in headers
    body = json.loads(request.content)
    assert body["max_tokens"] == 16000
    assert not set(SAMPLING) & set(body)
    (booked,) = sink.booked
    assert (booked.server, booked.model_id, booked.outcome) == (
        "anthropic",
        "claude-haiku-5-5",
        "ok",
    )
    assert booked.cost_status == "estimate"


def test_each_request_gets_the_deadline_plus_the_margin(env_file: Path) -> None:
    fake = Fake()
    _structured(_provider(env_file, fake), ListSink(), seconds=42)
    timeout = fake.seen[0].extensions["timeout"]
    assert timeout["read"] == 42 + models.REQUEST_MARGIN_SECONDS


def test_a_request_to_another_host_is_refused_before_it_is_sent(env_file: Path) -> None:
    fake = Fake()
    client = _anthropic(env_file, fake).http_client
    assert client is not None
    with pytest.raises(HostNotAllowedError):
        client.get("https://evil.example.com/v1/messages")
    with pytest.raises(HostNotAllowedError):
        client.get("http://api.anthropic.com/v1/messages")
    assert fake.seen == []


# --- structured replies ---


def test_structured_replies_use_json_schema_never_tools(env_file: Path) -> None:
    fake = Fake()
    sink = ListSink()
    reply = _structured(_provider(env_file, fake), sink)
    assert reply == ShapeReply(**ARGS["ShapeReply"])
    (body,) = fake.bodies()
    assert body["output_config"]["format"]["type"] == "json_schema"
    assert "tools" not in body
    assert not set(SAMPLING) & set(body)
    (booked,) = sink.booked
    assert booked.outcome == "ok" and booked.cost_status == "estimate"
    assert booked.input_tokens == 1000 and booked.output_tokens == 200


def test_the_scripted_and_openai_paths_keep_function_calling(env_file: Path) -> None:
    rec = Recorder()
    server = ModelServer("openai", OPENAI, "gpt-a", "gpt-b")
    provider = models.live_provider(server, env_file=env_file, transport=mock_transport(rec))
    reply = _structured(provider, ListSink())
    assert reply == ShapeReply(**ARGS["ShapeReply"])
    (seen,) = rec.seen
    assert seen.body["tools"][0]["function"]["name"] == "ShapeReply"
    assert "response_format" not in seen.body


# --- the tool loop keeps the whole reply ---


def test_the_tool_loop_sends_the_previous_replys_blocks_back(
    env_file: Path, tmp_path: Path
) -> None:
    ws = tmp_path / "ws"
    ws.mkdir()
    fake = Fake()
    req = BuildRequest(
        run_id="r-20261204-0a0b0c",
        workspace=ws,
        spec={"title": "Hi", "text": "A page.", "questions": []},
        standards=[],
        findings=[],
        round=0,
        max_builder_calls=5,
        models=_provider(env_file, fake),
        sink=ListSink(),
        run_check=lambda name: {"passed": True, "items": []},  # a passing done check
    )
    result = BuiltinBuilder().build(req)
    assert result["status"] == "done"
    assert (ws / "index.html").is_file()
    first, second = fake.bodies()
    for body in (first, second):
        assert body["tools"] and "tool_choice" not in body
        assert not set(SAMPLING) & set(body)
    assistant = second["messages"][-2]
    assert assistant["role"] == "assistant"
    assert assistant["content"][0] == THINKING
    assert assistant["content"][1]["type"] == "tool_use"
    assert assistant["content"][1]["id"] == "toolu_01"
    tool_result = second["messages"][-1]["content"][0]
    assert (tool_result["type"], tool_result["tool_use_id"]) == ("tool_result", "toolu_01")


# --- images ---

JPEG = b"\xff\xd8\xff\xe0" + b"\x00" * 64


def _review_req(env_file: Path, fake: Fake, shot: Path) -> ReviewRequest:
    return ReviewRequest(
        run_id="r-20261204-0a0b0c",
        workspace=shot.parent,
        spec={"title": "Hi", "text": "A page."},
        build={"summary": "done"},
        checks={"items": []},
        round=0,
        models=_provider(env_file, fake),
        sink=ListSink(),
        screenshot=shot,
    )


def test_an_image_part_reaches_the_request(env_file: Path, tmp_path: Path) -> None:
    shot = tmp_path / "review.jpg"
    shot.write_bytes(JPEG)
    fake = Fake()
    req = _review_req(env_file, fake, shot)
    assert LiveReviewer().review(req) == []
    assert req.notes["image"] is True
    (body,) = fake.bodies()
    (block,) = [b for b in body["messages"][-1]["content"] if b["type"] == "image"]
    assert block["source"]["type"] == "base64"
    assert block["source"]["media_type"] == "image/jpeg"
    assert block["source"]["data"].startswith("/9j/")
    assert body["output_config"]["format"]["schema"]["title"] == ReviewReply.__name__


def test_a_4xx_with_the_image_is_retried_without_it(env_file: Path, tmp_path: Path) -> None:
    shot = tmp_path / "review.jpg"
    shot.write_bytes(JPEG)
    fake = Fake(refuse_images=True)
    req = _review_req(env_file, fake, shot)
    assert LiveReviewer().review(req) == []
    assert req.notes["image"] is False
    first, second = fake.bodies()
    assert _has_image(first) and not _has_image(second)


# --- refusal and errors ---


@pytest.mark.parametrize("structured", [True, False])
def test_a_refusal_is_a_failed_call_with_its_cost_booked(env_file: Path, structured: bool) -> None:
    fake = Fake(stop="refusal")
    sink = ListSink()
    with pytest.raises(ModelRefusedError) as info:
        if structured:
            _structured(_provider(env_file, fake), sink)
        else:
            models.invoke_model(
                _provider(env_file, fake)("shape", "light"),
                [HumanMessage("hi")],
                seconds=10,
                what="shape",
                role="shape",
                sink=sink,
            )
    assert "refused" in str(info.value)
    (booked,) = sink.booked
    assert (booked.outcome, booked.error) == ("error", "refused")
    assert booked.cost_status == "estimate"
    assert booked.cost_usd is not None and booked.cost_usd > 0


@pytest.mark.parametrize("status", [429, 500, 503, 529])
def test_429_and_5xx_are_transient(env_file: Path, status: int) -> None:
    sink = ListSink()
    with pytest.raises(ModelTransientError) as info:
        _structured(_provider(env_file, Fake(status=status)), sink)
    assert info.value.status == status
    assert sink.booked[0].outcome == "error"
    assert sink.booked[0].cost_status == "unknown"


def test_no_connection_is_transient(env_file: Path) -> None:
    def down(request: httpx2.Request) -> httpx2.Response:
        raise httpx2.ConnectError("down", request=request)

    provider = models.live_provider(SERVER, env_file=env_file, transport=httpx2.MockTransport(down))
    with pytest.raises(ModelTransientError) as info:
        _structured(provider, ListSink())
    assert info.value.status is None
    assert info.value.cause == "APIConnectionError"


@pytest.mark.parametrize(
    ("status", "name"),
    [(401, "AuthenticationError"), (403, "PermissionDeniedError"), (404, "NotFoundError")],
)
def test_key_refused_and_unknown_model_keep_their_class(
    env_file: Path, status: int, name: str
) -> None:
    with pytest.raises(Exception) as info:
        _structured(_provider(env_file, Fake(status=status)), ListSink())
    assert not isinstance(info.value, ModelTransientError)
    assert models.provider_error_name(info.value) == name


# --- the OpenAI server ---


def test_the_openai_client_is_hardened_like_the_custom_one(env_file: Path) -> None:
    rec = Recorder()
    server = ModelServer("openai", OPENAI, "gpt-big", "gpt-small")
    provider = models.live_provider(server, env_file=env_file, transport=mock_transport(rec))
    model = provider("shape", "builder")
    assert isinstance(model, ChatOpenAI)
    assert model.openai_api_base == OPENAI
    assert model.max_retries == 0
    assert model.use_responses_api is False
    assert model.temperature is None
    assert model.http_client is not None
    assert model.http_client.follow_redirects is False
    assert model.http_client.trust_env is False
    assert models.server_of(model) == "openai"
    sink = ListSink()
    models.invoke_model(model, [HumanMessage("hi")], seconds=10, what="t", role="t", sink=sink)
    (seen,) = rec.seen
    assert seen.url.startswith("https://api.openai.com/v1/")
    assert seen.headers["authorization"] == f"Bearer {OAI_KEY}"
    assert "usage" not in seen.body
    (booked,) = sink.booked
    assert booked.server == "openai"
    assert booked.cost_status == "unknown"
