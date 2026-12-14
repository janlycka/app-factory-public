"""M24 Task 1 and G1: settings for a plain local server.

C1: `FACTORY_MODEL_LOCAL=1` marks a `custom` server local whatever its address (its calls
booked `local` at $0); unset, the address rule stays; a value other than `1`, `0` or empty
is refused by name. Settings and `factory settings` show it.
C2: on a `custom` server without `FACTORY_EMBEDDING_MODEL` no embedding call is made and
precedents use keyword search (the setup checklist says so in one line); with it set, the
named model is used. Other servers keep today's default.
C3: `FACTORY_IMAGE_MODEL` names the icon model directly, used although `GET /models` lists
no `output_modalities`; unset, today's behaviour.
G1: the new variables are in `.env.example` and in `docs/local-model-setup.md`.

Offline: `httpx.MockTransport` stands in for the server, a temp env file holds fake keys.
"""

import dataclasses
import json
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import httpx
import pytest
from langchain_core.messages import HumanMessage

from app_factory import config, cost, icons, library, models, setup_check
from app_factory.config import REPO_ROOT, Settings, validate_model_server
from app_factory.errors import SettingsError
from app_factory.library import Entry
from app_factory.models import LiveEmbedder, LiveModels, NoEmbeddingsError
from app_factory.runner import Engine, auto_approve
from app_factory.types import ModelCallRecord
from apps_helpers import join
from icon_fakes import ICON, FakeServer, IconKit, chat_reply, data_url
from proc import run_factory

NAMED = "https://myserver.lan/v1"
"""A custom server by host name: not local by the address rule (DNS can change)."""
NAMED_SERVER = {
    "server": "custom",
    "base_url": NAMED,
    "builder_model": "big",
    "light_model": "small",
}
IP_SERVER = {**NAMED_SERVER, "base_url": "http://192.168.1.50:4000/v1"}
OPENROUTER = {**NAMED_SERVER, "server": "openrouter", "base_url": "https://openrouter.ai/api/v1"}


class Sink:
    def __init__(self) -> None:
        self.booked: list[ModelCallRecord] = []

    def budget(self) -> str | None:
        return None

    def book(self, call: ModelCallRecord) -> None:
        self.booked.append(call)


@pytest.fixture
def env_file(tmp_path: Path) -> Path:
    path = tmp_path / "keys.env"
    path.write_text("OPENROUTER_API_KEY=sk-or-test\n")
    return path


def _env(tmp_path: Path, **extra: str) -> dict[str, str]:
    return {
        "FACTORY_DATA_DIR": str(tmp_path / "data"),
        "FACTORY_ENV_FILE": str(tmp_path / "empty.env"),
        "FACTORY_MODE": "live",
        "FACTORY_MODEL_SERVER": "custom",
        "FACTORY_MODEL_BASE_URL": NAMED,
        "FACTORY_MODEL_BUILDER": "big",
        "FACTORY_MODEL_LIGHT": "small",
        **extra,
    }


def _chat(request: httpx.Request) -> httpx.Response:
    return httpx.Response(
        200,
        json={
            "id": "c1",
            "object": "chat.completion",
            "created": 0,
            "model": "small",
            "choices": [
                {
                    "index": 0,
                    "message": {"role": "assistant", "content": "OK"},
                    "finish_reason": "stop",
                }
            ],
            "usage": {"prompt_tokens": 5, "completion_tokens": 1, "total_tokens": 6},
        },
    )


def _vectors(request: httpx.Request) -> httpx.Response:
    n = len(json.loads(request.content)["input"])
    return httpx.Response(
        200,
        json={
            "object": "list",
            "data": [
                {"object": "embedding", "index": i, "embedding": [0.1, 0.2]} for i in range(n)
            ],
            "model": "emb",
            "usage": {"prompt_tokens": 3, "total_tokens": 3},
        },
    )


# --- C1: FACTORY_MODEL_LOCAL ---


def test_c1_the_flag_is_read_and_bad_values_are_refused_by_name(tmp_path: Path) -> None:
    assert Settings.from_env(_env(tmp_path)).model_local is False
    assert Settings.from_env(_env(tmp_path, FACTORY_MODEL_LOCAL="1")).model_local is True
    assert Settings.from_env(_env(tmp_path, FACTORY_MODEL_LOCAL="0")).model_local is False
    assert Settings.from_env(_env(tmp_path, FACTORY_MODEL_LOCAL="")).model_local is False
    for bad in ("yes", "true", "2", "on"):
        with pytest.raises(SettingsError) as caught:
            Settings.from_env(_env(tmp_path, FACTORY_MODEL_LOCAL=bad))
        assert caught.value.fields == ["FACTORY_MODEL_LOCAL"]
        assert bad not in str(caught.value)


def test_c1_the_address_rule_is_unchanged_without_the_flag(tmp_path: Path) -> None:
    named = Settings.from_env(_env(tmp_path))
    assert config.current_model_server(named)[0].local is False
    ip = Settings.from_env(_env(tmp_path, FACTORY_MODEL_BASE_URL=IP_SERVER["base_url"]))
    assert config.current_model_server(ip)[0].local is True
    assert cost.call_cost_at(NAMED, "small", None) == (None, "unknown")
    assert cost.call_cost_at(IP_SERVER["base_url"], "small", None) == (0.0, "local")


def test_c1_the_flag_marks_only_a_custom_server_local(tmp_path: Path) -> None:
    flagged = Settings.from_env(_env(tmp_path, FACTORY_MODEL_LOCAL="1"))
    server = config.current_model_server(flagged)[0]
    assert server.local is True and server.to_dict() == NAMED_SERVER
    assert cost.call_cost_at(NAMED, "small", None, local=True) == (0.0, "local")
    # the vendors are never local, flag or not
    assert cost.call_cost_at(OPENROUTER["base_url"], "x", None, local=True) == (None, "unknown")
    on_openrouter = Settings.from_env(
        _env(
            tmp_path,
            FACTORY_MODEL_LOCAL="1",
            FACTORY_MODEL_SERVER="openrouter",
            FACTORY_MODEL_BASE_URL="",
        )
    )
    assert config.current_model_server(on_openrouter)[0].local is False


@pytest.mark.parametrize("flag", [True, False])
def test_c1_a_named_servers_chat_call_is_booked_local_only_with_the_flag(
    env_file: Path, flag: bool
) -> None:
    seen: list[httpx.Request] = []

    def handle(request: httpx.Request) -> httpx.Response:
        seen.append(request)
        return _chat(request)

    live = LiveModels(env_file, transport=httpx.MockTransport(handle), model_local=flag)
    sink = Sink()
    model = live.for_run(NAMED_SERVER)("shape", "light")
    models.invoke_model(model, [HumanMessage("hi")], seconds=5, what="t", role="shape", sink=sink)
    (call,) = sink.booked
    assert str(seen[0].url) == NAMED + "/chat/completions"
    expected = (0.0, "local") if flag else (None, "unknown")
    assert (call.cost_usd, call.cost_status, call.server) == (*expected, "custom")


def test_c1_an_embedding_and_an_icon_on_a_named_server_are_booked_local_with_it(
    env_file: Path,
) -> None:
    embed = LiveEmbedder(
        env_file, "emb", transport=httpx.MockTransport(_vectors), model_set=True, model_local=True
    )
    sink = Sink()
    embed(["a"], server=NAMED_SERVER, role="library", sink=sink)
    assert (sink.booked[0].cost_usd, sink.booked[0].cost_status) == (0.0, "local")

    srv = FakeServer()
    source = icons.LiveIconSource(env_file, transport=srv.transport(), model_local=True)
    sink = Sink()
    source.draw(NAMED_SERVER, "img", "a prompt", sink=sink)
    assert (sink.booked[0].cost_usd, sink.booked[0].cost_status) == (0.0, "local")


def test_c1_the_engine_passes_the_flag_on(tmp_path: Path) -> None:
    settings = dataclasses.replace(
        Settings.from_env(_env(tmp_path, FACTORY_MODEL_LOCAL="1")), precedents=True
    )
    eng = Engine(settings)
    try:
        assert eng._live.model_local is True
        assert isinstance(eng.embedder, LiveEmbedder) and eng.embedder.model_local is True
        assert isinstance(eng.icons, icons.LiveIconSource) and eng.icons.model_local is True
        assert eng.server_info() == {"server": "custom", "local": True}
    finally:
        eng.close()


def test_c1_the_settings_view_says_who_set_it(tmp_path: Path) -> None:
    flagged = config.model_settings_view(Settings.from_env(_env(tmp_path, FACTORY_MODEL_LOCAL="1")))
    assert flagged["local"] is True and flagged["local_set_by"] == "FACTORY_MODEL_LOCAL"
    plain = config.model_settings_view(Settings.from_env(_env(tmp_path)))
    assert plain["local"] is False and "local_set_by" not in plain
    by_ip = config.model_settings_view(
        Settings.from_env(
            _env(tmp_path, FACTORY_MODEL_LOCAL="1", FACTORY_MODEL_BASE_URL=IP_SERVER["base_url"])
        )
    )
    assert by_ip["local"] is True and "local_set_by" not in by_ip  # the address already is


def test_c1_factory_settings_prints_it(tmp_path: Path) -> None:
    (tmp_path / ".env").write_text(
        "FACTORY_MODE=live\nFACTORY_MODEL_SERVER=custom\n"
        f"FACTORY_MODEL_BASE_URL={NAMED}\nFACTORY_MODEL_LOCAL=1\n"
        "FACTORY_MODEL_BUILDER=big\nFACTORY_MODEL_LIGHT=small\n"
    )
    done = run_factory(["settings"], tmp_path / "data")
    assert done.returncode == 0, done.stderr
    lines = done.stdout.splitlines()
    assert "local: true" in lines and "local_set_by: FACTORY_MODEL_LOCAL" in lines


# --- C2: embeddings on a custom server ---


def test_c2_the_setting_records_whether_it_was_set(tmp_path: Path) -> None:
    unset = Settings.from_env(_env(tmp_path))
    assert unset.embedding_model_set is False
    assert unset.embedding_model == config.DEFAULT_EMBEDDING_MODEL
    named = Settings.from_env(_env(tmp_path, FACTORY_EMBEDDING_MODEL="nomic-embed"))
    assert named.embedding_model_set is True and named.embedding_model == "nomic-embed"


@pytest.mark.parametrize("server", [NAMED_SERVER, IP_SERVER])
def test_c2_a_custom_server_without_the_model_makes_no_call(env_file: Path, server: Any) -> None:
    seen: list[httpx.Request] = []

    def handle(request: httpx.Request) -> httpx.Response:
        seen.append(request)
        return _vectors(request)

    embed = LiveEmbedder(
        env_file, config.DEFAULT_EMBEDDING_MODEL, transport=httpx.MockTransport(handle),
        model_set=False,
    )  # fmt: skip
    with pytest.raises(NoEmbeddingsError):
        embed(["a"], server=server, role="library", sink=Sink())
    assert seen == []
    assert models.keyword_only_reason(NoEmbeddingsError(models.NO_EMBEDDINGS)) == "no-embeddings"


def test_c2_with_the_model_set_the_named_model_is_used(env_file: Path) -> None:
    seen: list[httpx.Request] = []

    def handle(request: httpx.Request) -> httpx.Response:
        seen.append(request)
        return _vectors(request)

    embed = LiveEmbedder(
        env_file, "nomic-embed", transport=httpx.MockTransport(handle), model_set=True
    )
    embed(["a"], server=IP_SERVER, role="library", sink=Sink())
    (req,) = seen
    assert json.loads(req.content)["model"] == "nomic-embed"


def test_c2_other_servers_keep_the_default(env_file: Path) -> None:
    seen: list[httpx.Request] = []

    def handle(request: httpx.Request) -> httpx.Response:
        seen.append(request)
        return _vectors(request)

    embed = LiveEmbedder(
        env_file, config.DEFAULT_EMBEDDING_MODEL, transport=httpx.MockTransport(handle),
        model_set=False,
    )  # fmt: skip
    embed(["a"], server=OPENROUTER, role="library", sink=Sink())
    (req,) = seen
    assert json.loads(req.content)["model"] == config.DEFAULT_EMBEDDING_MODEL


def test_c2_the_engine_passes_whether_it_was_set(tmp_path: Path) -> None:
    for extra, expected in (({}, False), ({"FACTORY_EMBEDDING_MODEL": "e"}, True)):
        settings = dataclasses.replace(Settings.from_env(_env(tmp_path, **extra)), precedents=True)
        eng = Engine(settings)
        try:
            assert isinstance(eng.embedder, LiveEmbedder)
            assert eng.embedder.model_set is expected
        finally:
            eng.close()


class _AtCustom:
    """The live embedder with every call sent to a custom server (a scripted run stores no
    server), so a whole run shows what the plan stage does with it."""

    def __init__(self, inner: LiveEmbedder) -> None:
        self.inner = inner
        self.model = inner.model

    def __call__(self, texts: Any, *, server: Any, role: str, sink: Any) -> list[list[float]]:
        return self.inner(texts, server=IP_SERVER, role=role, sink=sink)


@pytest.fixture
def _no_demo_entries(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(library, "demo_files", lambda: {})


@pytest.fixture
def engines() -> Iterator[list[Engine]]:
    made: list[Engine] = []
    yield made
    for e in made:
        e.close()


@pytest.mark.usefixtures("_no_demo_entries")
def test_c2_precedents_still_work_by_keyword(
    tmp_settings: Settings, env_file: Path, engines: list[Engine]
) -> None:
    seen: list[httpx.Request] = []

    def handle(request: httpx.Request) -> httpx.Response:
        seen.append(request)
        return _vectors(request)

    inner = LiveEmbedder(
        env_file, config.DEFAULT_EMBEDDING_MODEL, transport=httpx.MockTransport(handle),
        model_set=False,
    )  # fmt: skip
    eng = Engine(dataclasses.replace(tmp_settings, precedents=True), embedder=_AtCustom(inner))
    engines.append(eng)
    join(eng)
    assert eng.library is not None
    eng.library.add(
        Entry(id="demo-001", source="demo", title="Scripted app", spec="A one-page web app.")
    )
    run_id = eng.start("a todo app")
    view = auto_approve(eng, run_id)
    assert view.summary.status == "delivered"
    plan = eng.state(run_id).values["plan"]
    assert [p["id"] for p in plan["precedents"]] == ["demo-001"]
    events = [e for e in eng.record.events_after(0, run_id) if e.type == "precedents_keyword_only"]
    assert events and events[0].data == {"reason": "no-embeddings"}
    assert seen == []


def test_c2_the_setup_checklist_says_so_in_one_line(tmp_path: Path) -> None:
    unset = dataclasses.replace(Settings.from_env(_env(tmp_path)), precedents=True)
    note = setup_check.model_note(unset)
    assert note is not None and "\n" not in note and "FACTORY_EMBEDDING_MODEL" in note
    facts = setup_check.Facts(
        model="ok",
        ideas="off",
        polled=False,
        last_error=None,
        phone=False,
        outside=False,
        browser=None,
        flutter=None,
        model_note=note,
    )
    assert setup_check.items(facts)[0]["note"] == note
    named = dataclasses.replace(
        Settings.from_env(_env(tmp_path, FACTORY_EMBEDDING_MODEL="e")), precedents=True
    )
    assert setup_check.model_note(named) is None
    assert setup_check.model_note(dataclasses.replace(unset, precedents=False)) is None
    on_openrouter = dataclasses.replace(
        Settings.from_env(
            _env(tmp_path, FACTORY_MODEL_SERVER="openrouter", FACTORY_MODEL_BASE_URL="")
        ),
        precedents=True,
    )
    assert setup_check.model_note(on_openrouter) is None


# --- C3: FACTORY_IMAGE_MODEL ---

PLAIN_MODELS = [{"id": "small", "object": "model"}, {"id": "my-image", "object": "model"}]
"""A plain OpenAI-style `/models` list: no `output_modalities`."""


def test_c3_the_setting_is_read_and_a_bad_value_refused_by_name(tmp_path: Path) -> None:
    assert Settings.from_env(_env(tmp_path)).image_model is None
    assert Settings.from_env(_env(tmp_path, FACTORY_IMAGE_MODEL="my-image")).image_model == (
        "my-image"
    )
    with pytest.raises(SettingsError) as caught:
        Settings.from_env(_env(tmp_path, FACTORY_IMAGE_MODEL="has space"))
    assert caught.value.fields == ["FACTORY_IMAGE_MODEL"]


def _job(tmp_path: Path, srv: FakeServer, image_model: str | None) -> icons.Job:
    settings = Settings.for_data_dir(tmp_path / "data", env_file=tmp_path / "k.env")
    settings = dataclasses.replace(settings, image_model=image_model)
    ws = settings.workspaces_dir / "r-20261211-000001"
    ws.mkdir(parents=True)
    artifacts = settings.artifacts_dir / "r-20261211-000001"
    artifacts.mkdir(parents=True)
    (artifacts / "apk-x86_64.apk").write_bytes(b"x")
    import hashlib

    (artifacts / "apk-x86_64.apk.sha256").write_text(hashlib.sha256(b"x").hexdigest() + "\n")
    server = validate_model_server(*IP_SERVER.values())
    return icons.Job(
        ws=ws,
        artifacts=artifacts,
        settings=settings,
        server=server,
        source=icons.LiveIconSource(tmp_path / "k.env", transport=srv.transport(), server=server),
        sink=Sink(),
        spec={"title": "t", "text": "x"},
        kit=IconKit(),
        run_id="r-20261211-000001",
    )


def test_c3_the_named_image_model_draws_although_models_lists_no_modalities(
    tmp_path: Path,
) -> None:
    srv = FakeServer(models=list(PLAIN_MODELS))
    srv.chat = lambda r: httpx.Response(200, json=chat_reply(data_url(ICON)))
    entry = icons.dress(_job(tmp_path, srv, "my-image"))
    assert entry["drawn"] is True and entry["model"] == "my-image"
    (body,) = srv.bodies("/chat/completions")
    assert body["model"] == "my-image"


def test_c3_unset_a_plain_list_still_means_no_image_model(tmp_path: Path) -> None:
    srv = FakeServer(models=list(PLAIN_MODELS))
    entry = icons.dress(_job(tmp_path, srv, None))
    assert entry["drawn"] is False and entry["reason"] == icons.NO_MODELS
    assert srv.paths() == ["GET /v1/models"]


def test_c3_the_icon_model_view_says_it_is_set_by_env() -> None:
    view = icons.models_view([], None, set(), env_model="my-image")
    assert view["model"] == "my-image" and view["source"] == "env"
    assert [m["id"] for m in view["models"]] == ["my-image"] and view["line"] is None
    listed = icons.models_view(["a", "my-image"], "a", set(), env_model="my-image")
    assert listed["model"] == "my-image" and [m["id"] for m in listed["models"]] == [
        "my-image",
        "a",
    ]
    unchanged = icons.models_view(["a"], None, set())
    assert unchanged["source"] == "default" and unchanged["model"] == "a"


# --- G1: the guide and .env.example ---

NEW_VARIABLES = ("FACTORY_MODEL_LOCAL", "FACTORY_EMBEDDING_MODEL", "FACTORY_IMAGE_MODEL")


def test_g1_the_new_variables_are_in_env_example_and_the_guide() -> None:
    example = (REPO_ROOT / ".env.example").read_text(encoding="utf-8")
    guide = (REPO_ROOT / "docs" / "local-model-setup.md").read_text(encoding="utf-8")
    commented = [line.lstrip("# ") for line in example.splitlines() if line.startswith("#")]
    for name in NEW_VARIABLES:
        assert any(line.startswith(f"{name}=") for line in commented), name
        assert name in guide, name
    assert "Retry-After" in guide
    assert "the model server timed out" in guide
    assert "5 minutes" in guide
    # what M24 fixed is gone from the troubleshooting
    assert "Use the private IP address." not in guide
    assert "with no wait between tries" not in guide
