"""L2 (ADR-015 section 3): `models.embed` is the one entry point for embeddings.

The pinned client, the deadline, booking by `call_cost_at`'s URL rules (local $0, OpenRouter
its cost, a remote custom server unknown and counted at $0.50), the budget checked first;
deadline, transport, HTTP or pinning failures and the `anthropic` kind give keyword-only
search with a `precedents_keyword_only` event; `CapReachedError` and `MeterError` stop the
run. Offline: an `httpx.MockTransport` stands in for the server, a fake key in a temp env
file.
"""

import dataclasses
import json
import time
from collections.abc import Callable, Iterator
from pathlib import Path
from typing import Any

import httpx
import openai
import pytest

from app_factory import caps, library, models
from app_factory.config import Settings
from app_factory.errors import (
    CapReachedError,
    HostNotAllowedError,
    MeterError,
    ModelDeadlineError,
)
from app_factory.library import Entry
from app_factory.models import LiveEmbedder, NoEmbeddingsError
from app_factory.runner import Engine, auto_approve
from app_factory.scripted import (
    SCRIPTED_EMBEDDING_MODEL,
    ScriptedEmbedder,
    ScriptedEmbeddingClient,
    scripted_vector,
)
from app_factory.types import ModelCallRecord
from apps_helpers import join

LOCAL = {
    "server": "custom",
    "base_url": "http://127.0.0.1:8099/v1",
    "builder_model": "m",
    "light_model": "m",
}
REMOTE = {**LOCAL, "base_url": "https://models.example.net/v1"}
OPENROUTER = {**LOCAL, "server": "openrouter", "base_url": "https://openrouter.ai/api/v1"}
OPENAI = {**LOCAL, "server": "openai", "base_url": "https://api.openai.com/v1"}
ANTHROPIC = {**LOCAL, "server": "anthropic", "base_url": "https://api.anthropic.com"}


class Sink:
    def __init__(self, reason: str | None = None, fail: bool = False) -> None:
        self.reason = reason
        self.fail = fail
        self.booked: list[ModelCallRecord] = []

    def budget(self) -> str | None:
        return self.reason

    def book(self, call: ModelCallRecord) -> None:
        if self.fail:
            raise RuntimeError("disk full")
        self.booked.append(call)


def _reply(n: int = 1, cost: float | None = None, tokens: int = 7) -> dict[str, Any]:
    usage: dict[str, Any] = {"prompt_tokens": tokens, "total_tokens": tokens}
    if cost is not None:
        usage["cost"] = cost
    return {
        "object": "list",
        "data": [
            {"object": "embedding", "index": i, "embedding": [0.1 * (i + 1), 0.2, 0.3]}
            for i in range(n)
        ],
        "model": "text-embedding-3-small",
        "usage": usage,
    }


@dataclasses.dataclass
class Server:
    handler: Callable[[httpx.Request], httpx.Response]
    seen: list[httpx.Request] = dataclasses.field(default_factory=list)

    def transport(self) -> httpx.MockTransport:
        def handle(request: httpx.Request) -> httpx.Response:
            self.seen.append(request)
            return self.handler(request)

        return httpx.MockTransport(handle)


@pytest.fixture
def env_file(tmp_path: Path) -> Path:
    path = tmp_path / "keys.env"
    path.write_text(
        "OPENROUTER_API_KEY=sk-or-test\nOPENAI_API_KEY=sk-test\nANTHROPIC_API_KEY=sk-ant-test\n"
    )
    return path


def _embedder(env_file: Path, server: Server, model: str = "openai/text-embedding-3-small"):
    return LiveEmbedder(env_file, model, transport=server.transport())


# --- the call and its booking ---


def test_a_local_server_is_booked_at_zero_local(env_file: Path) -> None:
    srv = Server(lambda r: httpx.Response(200, json=_reply(2, cost=0.5)))
    sink = Sink()
    out = _embedder(env_file, srv)(["a", "b"], server=LOCAL, role="library", sink=sink)
    assert out[0] == pytest.approx([0.1, 0.2, 0.3]) and len(out) == 2
    (call,) = sink.booked
    assert (call.cost_usd, call.cost_status, call.server) == (0.0, "local", "custom")
    assert (call.role, call.outcome, call.input_tokens) == ("library", "ok", 7)
    (req,) = srv.seen
    assert str(req.url) == "http://127.0.0.1:8099/v1/embeddings"
    body = json.loads(req.content)
    assert body["model"] == "openai/text-embedding-3-small"
    assert body["input"] == ["a", "b"]
    assert "usage" not in body  # OpenRouter's own field goes to OpenRouter only


def test_openrouter_is_booked_at_its_reported_cost(env_file: Path) -> None:
    srv = Server(lambda r: httpx.Response(200, json=_reply(1, cost=0.00002)))
    sink = Sink()
    _embedder(env_file, srv)(["a"], server=OPENROUTER, role="precedents", sink=sink)
    (call,) = sink.booked
    assert (call.cost_usd, call.cost_status, call.server) == (0.00002, "reported", "openrouter")
    body = json.loads(srv.seen[0].content)
    assert body["usage"] == {"include": True}
    assert srv.seen[0].headers["authorization"] == "Bearer sk-or-test"


def test_a_remote_custom_server_is_unknown_and_counts_050(env_file: Path) -> None:
    srv = Server(lambda r: httpx.Response(200, json=_reply(1, cost=0.0)))
    sink = Sink()
    _embedder(env_file, srv)(["a"], server=REMOTE, role="library", sink=sink)
    (call,) = sink.booked
    assert (call.cost_usd, call.cost_status) == (None, "unknown")  # a reported 0 never counts
    assert caps.UNKNOWN_CALL_WORST_USD == 0.50


def test_the_openai_kind_drops_the_prefix(env_file: Path) -> None:
    srv = Server(lambda r: httpx.Response(200, json=_reply(1)))
    _embedder(env_file, srv)(["a"], server=OPENAI, role="library", sink=Sink())
    assert json.loads(srv.seen[0].content)["model"] == "text-embedding-3-small"
    assert srv.seen[0].headers["authorization"] == "Bearer sk-test"


def test_the_anthropic_kind_has_no_embeddings_and_makes_no_call(env_file: Path) -> None:
    srv = Server(lambda r: httpx.Response(200, json=_reply(1)))
    sink = Sink()
    with pytest.raises(NoEmbeddingsError) as err:
        _embedder(env_file, srv)(["a"], server=ANTHROPIC, role="library", sink=sink)
    assert srv.seen == [] and sink.booked == []
    assert models.keyword_only_reason(err.value) == "no-embeddings"


def test_the_budget_is_checked_first(env_file: Path) -> None:
    srv = Server(lambda r: httpx.Response(200, json=_reply(1)))
    sink = Sink(reason="cap:cost")
    with pytest.raises(CapReachedError) as err:
        _embedder(env_file, srv)(["a"], server=LOCAL, role="library", sink=sink)
    assert srv.seen == [] and sink.booked == []
    assert models.keyword_only_reason(err.value) is None  # it stops the run


def test_a_failed_meter_raises_meter_error(env_file: Path) -> None:
    srv = Server(lambda r: httpx.Response(200, json=_reply(1)))
    with pytest.raises(MeterError) as err:
        _embedder(env_file, srv)(["a"], server=LOCAL, role="library", sink=Sink(fail=True))
    assert models.keyword_only_reason(err.value) is None


# --- failures that allow keyword-only search ---


@pytest.mark.parametrize(
    ("status", "reason"), [(400, "http"), (404, "http"), (429, "http"), (503, "http")]
)
def test_an_http_status_gives_keyword_only(env_file: Path, status: int, reason: str) -> None:
    srv = Server(lambda r: httpx.Response(status, json={"error": {"message": "no"}}))
    sink = Sink()
    with pytest.raises(Exception) as err:
        _embedder(env_file, srv)(["a"], server=LOCAL, role="library", sink=sink)
    assert models.keyword_only_reason(err.value) == reason
    (call,) = sink.booked
    assert call.outcome == "error"
    assert len(srv.seen) == 1  # max_retries=0


def test_a_transport_failure_gives_keyword_only(env_file: Path) -> None:
    def refuse(request: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError("refused", request=request)

    sink = Sink()
    with pytest.raises(Exception) as err:
        _embedder(env_file, Server(refuse))(["a"], server=LOCAL, role="library", sink=sink)
    assert models.keyword_only_reason(err.value) == "transport"
    assert sink.booked[0].outcome == "error"


def test_the_deadline_bounds_the_call() -> None:
    client = ScriptedEmbeddingClient(fail=lambda: time.sleep(2))
    sink = Sink()
    started = time.monotonic()
    with pytest.raises(ModelDeadlineError) as err:
        models.embed(
            ["a"],
            client=client,
            model=SCRIPTED_EMBEDDING_MODEL,
            base_url=None,
            role="library",
            sink=sink,
            seconds=0.2,
        )
    assert time.monotonic() - started < 1.5
    assert sink.booked[0].outcome == "deadline"
    assert models.keyword_only_reason(err.value) == "deadline"
    assert models.EMBED_SECONDS == 20.0


def test_a_request_to_another_host_is_refused_before_it_is_sent() -> None:
    srv = Server(lambda r: httpx.Response(200, json=_reply(1)))
    pinned, _ = models._http_clients(LOCAL["base_url"], srv.transport(), 5.0)
    client = openai.OpenAI(
        base_url="https://elsewhere.example/v1", api_key="x", http_client=pinned, max_retries=0
    )
    sink = Sink()
    with pytest.raises(HostNotAllowedError) as err:
        models.embed(
            ["a"], client=client, model="m", base_url=LOCAL["base_url"], role="r", sink=sink
        )
    assert srv.seen == []
    assert models.keyword_only_reason(err.value) == "host"
    assert sink.booked[0].outcome == "error"


def test_the_scripted_embedder_runs_under_the_deadline_and_costs_zero() -> None:
    emb = ScriptedEmbedder()
    sink = Sink()
    (vec,) = emb(["Shopping list"], server=None, role="library", sink=sink)
    assert vec == scripted_vector("Shopping list")
    assert len(vec) == 64
    assert emb.client.calls == [(("Shopping list",), True)]
    (call,) = sink.booked
    assert (call.cost_usd, call.cost_status, call.model_id) == (0.0, "scripted", emb.model)


def test_the_scripted_vector_is_stable_and_normalised() -> None:
    a = scripted_vector("Shopping LIST shopping")
    assert a == scripted_vector("shopping list shopping")
    assert sum(x * x for x in a) == pytest.approx(1.0)
    assert scripted_vector("!!!") == [0.0] * 64
    source = Path(models.__file__).with_name("scripted.py").read_text(encoding="utf-8")
    assert "blake2b" in source


# --- in a run: keyword-only, or the run stops ---


@dataclasses.dataclass
class FailingEmbedder:
    error: Exception
    model: str = "test-embedder"
    calls: int = 0

    def __call__(self, texts: Any, *, server: Any, role: str, sink: Any) -> list[list[float]]:
        self.calls += 1
        raise self.error


def _engine(tmp_settings: Settings, embedder: Any) -> Engine:
    settings = dataclasses.replace(tmp_settings, precedents=True)
    eng = Engine(settings, embedder=embedder)
    assert eng.library is not None
    join(eng)  # the start sweep is done before the entry exists: it never embeds it
    eng.library.add(
        Entry(id="demo-001", source="demo", title="Scripted app", spec="A one-page web app.")
    )
    return eng


@pytest.fixture(autouse=True)
def _no_demo_entries(monkeypatch: pytest.MonkeyPatch) -> None:
    """The package's demo entries are left out, so each run sees only its own fixture."""
    monkeypatch.setattr(library, "demo_files", lambda: {})


@pytest.fixture
def engines() -> Iterator[list[Engine]]:
    made: list[Engine] = []
    yield made
    for e in made:
        e.close()


@pytest.mark.parametrize(
    ("error", "reason"),
    [
        (NoEmbeddingsError("no-embeddings"), "no-embeddings"),
        (ModelDeadlineError("embed gave no answer"), "deadline"),
        (HostNotAllowedError("refused"), "host"),
        (models.ModelTransientError("embed", "APIConnectionError"), "transport"),
    ],
)
def test_a_failed_embedding_gives_keyword_only_precedents(
    tmp_settings: Settings, engines: list[Engine], error: Exception, reason: str
) -> None:
    eng = _engine(tmp_settings, FailingEmbedder(error))
    engines.append(eng)
    run_id = eng.start("a todo app")
    view = auto_approve(eng, run_id)
    assert view.summary.status == "delivered"
    plan = eng.state(run_id).values["plan"]
    assert [p["id"] for p in plan["precedents"]] == ["demo-001"]
    assert plan["precedents"][0]["embedding_rank"] is None
    events = [e for e in eng.record.events_after(0, run_id) if e.type == "precedents_keyword_only"]
    assert events and events[0].data == {"reason": reason} and events[0].stage == "plan"


@pytest.mark.parametrize(
    ("error", "stop"),
    [(CapReachedError("cap:cost"), "cap:cost"), (MeterError("the meter failed"), "refused:meter")],
)
def test_cap_and_meter_errors_stop_the_run(
    tmp_settings: Settings, engines: list[Engine], error: Exception, stop: str
) -> None:
    emb = FailingEmbedder(error)
    eng = _engine(tmp_settings, emb)
    engines.append(eng)
    run_id = eng.start("a todo app")
    view = auto_approve(eng, run_id)
    assert view.summary.status == "stopped"
    assert view.summary.stop_reason == stop
    assert emb.calls == 1  # never retried
    assert "build" not in [s.stage for s in view.stages]
