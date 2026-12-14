"""K1, K2 (M20; ADR-023 section 1): `GET /setup` answers the seven items in a fixed order,
each with `id`, `ok`, `optional`, `label`, `todo` and `where`, in ADR-023's words, and
`complete`. Each item's `ok` and todo follow ADR-023's table.

Offline: the real engine with the scripted model, or live mode over a mock transport; a
fake GitHub (`ideas_fixtures.FakeGitHub`); fake probes (the real child is K4's)."""

from __future__ import annotations

from collections.abc import Callable, Iterator
from pathlib import Path
from typing import Any

import httpx
import pytest
from fastapi.testclient import TestClient

from app_factory import api, graph, outside_builder, setup_check
from app_factory.config import Settings
from app_factory.ideas import GitHubIdeasSource, LocalIdeasSource
from app_factory.record import utc_now
from app_factory.runner import Engine
from ideas_fixtures import REPO, FakeGitHub, row, write_folder
from stub_openai import Recorder, mock_transport

TOKEN = "t" * 40
AUTH = {"Authorization": f"Bearer {TOKEN}"}
OR_KEY = "sk-or-v1-k1-setup-key"
GH_TOKEN = "github_pat_k1_setup_token_0123456789"

ORDER = ["model", "ideas", "token", "browser", "phone", "outside", "flutter"]
LABELS = {
    "model": "A model answers",
    "ideas": "The ideas repository can be read",
    "token": "The GitHub token works",
    "browser": "The browser check runs",
    "phone": "The phone has sent an idea",
    "outside": "An outside builder was found",
    "flutter": "Phone apps can be built",
}
OPTIONAL = {"outside", "flutter"}

TODO_SCRIPTED = "Add FACTORY_MODE=live to .env and restart the engine."
TODO_REFUSED = "Open Settings, choose your model server, enter its key in .env, and press Check."
TODO_FAILED = "Open Settings, check the model server and press Check."
TODO_IDEAS_OFF = "Add FACTORY_IDEAS_REPO and GITHUB_TOKEN to .env and restart the engine."
TODO_TOKEN = (
    "Make a fine-grained token with Contents: read for the ideas repository and put it in"
    " .env as GITHUB_TOKEN. Then restart the engine."
)
TODO_BROWSER = "Run: cd engine && uv run playwright install chromium, then press Refresh."
TODO_PHONE = (
    "Install App Factory's phone app (phone/ in this repository: build it with flutter build"
    " apk, or ask for the release file), set it up with the same repository, and send a new"
    " idea after the ideas row is green."
)
TODO_OUTSIDE = "Optional: install Claude Code or OpenCode to build with it."
TODO_FLUTTER = "Optional: run factory flutter setup (about 10 minutes, needs the network once)."


def _ideas_todo(status: str) -> str:
    return (
        f"The last check of the ideas repository failed ({status}). Check the repository"
        " name and that the token can read it. Then restart the engine."
    )


def _settings(
    tmp_path: Path,
    *,
    mode: str = "scripted",
    key: bool = True,
    ideas: dict[str, str] | None = None,
) -> Settings:
    tmp_path.mkdir(parents=True, exist_ok=True)
    env_file = tmp_path / "keys.env"
    lines = [f"GITHUB_TOKEN={GH_TOKEN}"]
    if key:
        lines.append(f"OPENROUTER_API_KEY={OR_KEY}")
    env_file.write_text("\n".join(lines) + "\n")
    return Settings.from_env(
        {
            "FACTORY_DATA_DIR": str(tmp_path / "data"),
            "FACTORY_ENV_FILE": str(env_file),
            "FACTORY_MODE": mode,
            **(ideas or {}),
        }
    )


def fake_probes(browser: bool | None = None, flutter: bool | None = None) -> setup_check.Probes:
    """Probes whose outcome is set at once (None: never run)."""
    probes = setup_check.Probes(
        browser=setup_check.Probe(lambda: bool(browser)),
        flutter=setup_check.Probe(lambda: bool(flutter)),
    )
    if browser is not None:
        probes.browser.run_once()
    if flutter is not None:
        probes.flutter.run_once()
    return probes


@pytest.fixture
def make(tmp_path: Path) -> Iterator[Callable[..., tuple[TestClient, Engine]]]:
    engines: list[Engine] = []

    def build(
        settings: Settings, probes: setup_check.Probes | None = None, **kwargs: Any
    ) -> tuple[TestClient, Engine]:
        engine = Engine(settings, **kwargs)
        engines.append(engine)
        service = setup_check.service_for(engine, probes or fake_probes())
        app = api.create_app(
            engine, engine.record, TOKEN, graph.graph_description(), mode=settings.mode,
            setup=service,
        )  # fmt: skip
        return TestClient(app), engine

    yield build
    for e in engines:
        e.close()


def _setup(client: TestClient) -> dict[str, Any]:
    resp = client.get("/setup", headers=AUTH)
    assert resp.status_code == 200, resp.text
    return resp.json()


def _item(body: dict[str, Any], item_id: str) -> dict[str, Any]:
    return next(i for i in body["items"] if i["id"] == item_id)


@pytest.fixture(autouse=True)
def _no_outside_builder(monkeypatch: pytest.MonkeyPatch) -> None:
    """The machine's own Claude Code or OpenCode must not decide a test."""
    monkeypatch.setattr(outside_builder, "find", lambda _name, _settings: None)


def _github(fake: FakeGitHub) -> dict[str, Any]:
    return {"ideas_source": GitHubIdeasSource(REPO, GH_TOKEN, transport=fake.transport())}


IDEAS_REPO = {"FACTORY_IDEAS_REPO": REPO}


# --- K1: the shape ---


def test_k1_seven_items_in_order_with_the_adr_words(tmp_path: Path, make: Any) -> None:
    client, _ = make(_settings(tmp_path))
    body = _setup(client)
    assert set(body) == {"items", "complete"}
    assert [i["id"] for i in body["items"]] == ORDER
    for item in body["items"]:
        assert set(item) == {"id", "ok", "optional", "label", "todo", "where", "note"}
        assert item["note"] is None
        assert item["label"] == LABELS[item["id"]]
        # the token row does not apply with ideas off: it is optional then (close-out fix 1)
        assert item["optional"] is (item["id"] in OPTIONAL or item["id"] == "token")
        if item["ok"] is False:
            assert isinstance(item["todo"], str) and item["todo"]
        else:
            assert item["todo"] is None
            assert item["where"] is None
    # a clean scripted install: nothing is known to work, so it is not complete
    assert body["complete"] is False
    assert _item(body, "outside") == {
        "id": "outside",
        "ok": False,
        "optional": True,
        "label": LABELS["outside"],
        "todo": TODO_OUTSIDE,
        "where": None,
        "note": None,
    }
    assert _item(body, "browser")["ok"] is None  # not probed yet
    assert _item(body, "flutter")["ok"] is None


def test_k1_complete_only_when_every_required_item_is_true(tmp_path: Path, make: Any) -> None:
    fake = FakeGitHub()
    fake.commit([row(1)])
    rec = Recorder()
    settings = _settings(tmp_path, mode="live", ideas=IDEAS_REPO)
    probes = fake_probes(browser=True, flutter=False)  # an optional item may stay false
    client, engine = make(
        settings, probes, http_transport=mock_transport(rec, cost=0.0001), **_github(fake)
    )
    assert client.post("/settings/models/test", headers=AUTH).json()["ok"] is True
    engine.ideas.poll()  # baseline
    fake.commit([row(1), row(2)])
    engine.ideas.poll()  # idea-002 pulled
    body = _setup(client)
    oks = {i["id"]: i["ok"] for i in body["items"]}
    assert oks == {
        "model": True,
        "ideas": True,
        "token": True,
        "browser": True,
        "phone": True,
        "outside": False,
        "flutter": False,
    }
    assert body["complete"] is True


def test_k1_null_counts_as_not_complete(tmp_path: Path, make: Any) -> None:
    fake = FakeGitHub()
    fake.commit([row(1)])
    rec = Recorder()
    settings = _settings(tmp_path, mode="live", ideas=IDEAS_REPO)
    client, engine = make(
        settings, fake_probes(browser=None), http_transport=mock_transport(rec), **_github(fake)
    )
    client.post("/settings/models/test", headers=AUTH)
    engine.ideas.poll()
    fake.commit([row(1), row(2)])
    engine.ideas.poll()
    body = _setup(client)
    assert _item(body, "browser")["ok"] is None
    assert all(i["ok"] is True for i in body["items"] if i["id"] not in ("browser", *OPTIONAL))
    assert body["complete"] is False


# --- K2: model ---


def test_k2_model_scripted_mode(tmp_path: Path, make: Any) -> None:
    client, _ = make(_settings(tmp_path, mode="scripted"))
    model = _item(_setup(client), "model")
    assert (model["ok"], model["todo"], model["where"]) == (False, TODO_SCRIPTED, "settings-model")


def test_k2_model_null_before_any_test(tmp_path: Path, make: Any) -> None:
    client, _ = make(_settings(tmp_path, mode="live"), http_transport=mock_transport(Recorder()))
    model = _item(_setup(client), "model")
    assert (model["ok"], model["todo"], model["where"]) == (None, None, None)


def test_k2_model_settings_refused_without_a_key(tmp_path: Path, make: Any) -> None:
    rec = Recorder()
    settings = _settings(tmp_path, mode="live", key=False)
    client, _ = make(settings, http_transport=mock_transport(rec))
    model = _item(_setup(client), "model")
    assert (model["ok"], model["todo"], model["where"]) == (False, TODO_REFUSED, "settings-model")
    assert rec.seen == []


def test_k2_model_failed_call(tmp_path: Path, make: Any) -> None:
    rec = Recorder()
    settings = _settings(tmp_path, mode="live")
    client, _ = make(settings, http_transport=mock_transport(rec, status=401))
    assert client.post("/settings/models/test", headers=AUTH).json()["ok"] is False
    model = _item(_setup(client), "model")
    assert (model["ok"], model["todo"], model["where"]) == (False, TODO_FAILED, "settings-model")


def test_k2_model_passing_test_survives_a_restart(tmp_path: Path, make: Any) -> None:
    settings = _settings(tmp_path, mode="live")
    client, engine = make(settings, http_transport=mock_transport(Recorder(), cost=0.0001))
    assert client.post("/settings/models/test", headers=AUTH).json()["ok"] is True
    assert _item(_setup(client), "model")["ok"] is True
    engine.close()
    again, _ = make(settings, http_transport=mock_transport(Recorder()))
    model = _item(_setup(again), "model")
    assert (model["ok"], model["todo"], model["where"]) == (True, None, None)


def test_k2_model_reads_the_newest_test(tmp_path: Path, make: Any) -> None:
    settings = _settings(tmp_path, mode="live")
    client, _ = make(settings, http_transport=mock_transport(Recorder(), cost=0.0001))
    client.post("/settings/models/test", headers=AUTH)
    _, failing = make(settings, http_transport=mock_transport(Recorder(), status=401))
    failing.test_model_settings()
    assert _item(_setup(client), "model")["ok"] is False


# --- K2: ideas and token ---


def test_k2_ideas_off(tmp_path: Path, make: Any) -> None:
    client, _ = make(_settings(tmp_path))
    body = _setup(client)
    ideas = _item(body, "ideas")
    assert (ideas["ok"], ideas["todo"], ideas["where"]) == (False, TODO_IDEAS_OFF, None)
    assert _item(body, "token")["ok"] is None
    phone = _item(body, "phone")
    assert (phone["ok"], phone["todo"]) == (False, TODO_PHONE)


def test_k2_before_the_first_poll(tmp_path: Path, make: Any) -> None:
    fake = FakeGitHub()
    fake.commit([row(1)])
    client, _ = make(_settings(tmp_path, ideas=IDEAS_REPO), **_github(fake))
    body = _setup(client)
    assert _item(body, "ideas")["ok"] is None
    assert _item(body, "token")["ok"] is None
    assert fake.requests == []  # the route polls nothing


def _failing(status: int, headers: dict[str, str] | None = None) -> FakeGitHub:
    fake = FakeGitHub()
    fake.commit([row(1)])
    fake.override = lambda _req: httpx.Response(status, json={"message": "no"}, headers=headers)
    return fake


@pytest.mark.parametrize(
    ("status", "headers", "ideas_status", "token_ok"),
    [
        (401, None, "401 commit: not read", False),
        (403, None, "403 commit: not read", False),
        (403, {"retry-after": "60"}, "403 commit: rate limited", True),
        (404, None, "404 commit: not read", True),
    ],
    ids=["401", "plain-403", "rate-limited-403", "404"],
)
def test_k2_ideas_and_token_after_a_failed_poll(
    tmp_path: Path,
    make: Any,
    status: int,
    headers: dict[str, str] | None,
    ideas_status: str,
    token_ok: bool,
) -> None:
    fake = _failing(status, headers)
    client, engine = make(_settings(tmp_path, ideas=IDEAS_REPO), **_github(fake))
    engine.ideas.poll()
    body = _setup(client)
    ideas = _item(body, "ideas")
    assert (ideas["ok"], ideas["todo"], ideas["where"]) == (False, _ideas_todo(ideas_status), None)
    token = _item(body, "token")
    assert token["ok"] is token_ok
    assert token["todo"] == (None if token_ok else TODO_TOKEN)
    assert token["where"] is None
    assert GH_TOKEN not in str(body)


def test_k2_ideas_and_token_fine(tmp_path: Path, make: Any) -> None:
    fake = FakeGitHub()
    fake.commit([row(1)])
    client, engine = make(_settings(tmp_path, ideas=IDEAS_REPO), **_github(fake))
    engine.ideas.poll()
    body = _setup(client)
    assert _item(body, "ideas")["ok"] is True
    assert _item(body, "token")["ok"] is True
    # the first poll only fixes the baseline: no idea has come from the phone yet
    assert _item(body, "phone")["ok"] is False


def test_k2_folder_source_has_no_token_row(tmp_path: Path, make: Any) -> None:
    folder = tmp_path / "ideas"
    write_folder(folder, [row(1)])
    settings = _settings(tmp_path, ideas={"FACTORY_IDEAS_DIR": str(folder)})
    client, engine = make(settings, ideas_source=LocalIdeasSource(folder))
    engine.ideas.poll()
    body = _setup(client)
    assert _item(body, "ideas")["ok"] is True
    token = _item(body, "token")
    assert (token["ok"], token["todo"]) == (None, None)


def test_k2_folder_source_completes_when_the_rest_is_green(tmp_path: Path, make: Any) -> None:
    """Close-out fix 1: the token row does not apply to a folder source; it is optional
    and null, and the checklist can be complete."""
    folder = tmp_path / "ideas"
    write_folder(folder, [row(1)])
    settings = _settings(tmp_path, mode="live", ideas={"FACTORY_IDEAS_DIR": str(folder)})
    client, engine = make(
        settings,
        fake_probes(browser=True, flutter=False),
        http_transport=mock_transport(Recorder(), cost=0.0001),
        ideas_source=LocalIdeasSource(folder),
    )
    assert client.post("/settings/models/test", headers=AUTH).json()["ok"] is True
    engine.ideas.poll()
    key = engine.ideas.source.key
    engine.record.add_idea_in(key, "idea-002", "throwaway/x.md", "X", at=utc_now(), text="t")
    body = _setup(client)
    token = _item(body, "token")
    assert (token["ok"], token["optional"], token["todo"]) == (None, True, None)
    assert body["complete"] is True


def test_k2_ideas_off_token_row_is_optional(tmp_path: Path, make: Any) -> None:
    client, _ = make(_settings(tmp_path))
    token = _item(_setup(client), "token")
    assert (token["ok"], token["optional"]) == (None, True)


def test_k2_github_token_row_stays_required_before_the_first_poll(
    tmp_path: Path, make: Any
) -> None:
    fake = FakeGitHub()
    fake.commit([row(1)])
    client, _ = make(_settings(tmp_path, ideas=IDEAS_REPO), **_github(fake))
    token = _item(_setup(client), "token")
    assert (token["ok"], token["optional"]) == (None, False)


# --- K2: phone ---


@pytest.mark.parametrize("skipped", [None, "spec file not found"], ids=["pulled", "skipped"])
def test_k2_phone_true_for_a_pulled_or_skipped_idea(
    tmp_path: Path, make: Any, skipped: str | None
) -> None:
    fake = FakeGitHub()
    fake.commit([row(1)])
    client, engine = make(_settings(tmp_path, ideas=IDEAS_REPO), **_github(fake))
    engine.ideas.poll()
    key = f"github:{REPO}"
    text = None if skipped else "an idea"
    engine.record.add_idea_in(
        key,
        "idea-002",
        "throwaway/x.md",
        "X",
        at=utc_now(),
        text=text,
        skipped_reason=skipped,
    )
    phone = _item(_setup(client), "phone")
    assert (phone["ok"], phone["todo"], phone["where"]) == (True, None, None)


def test_k2_phone_reads_only_the_configured_source(tmp_path: Path, make: Any) -> None:
    fake = FakeGitHub()
    fake.commit([row(1)])
    client, engine = make(_settings(tmp_path, ideas=IDEAS_REPO), **_github(fake))
    engine.record.add_idea_in(
        "github:someone/other", "idea-002", "throwaway/x.md", "X", at=utc_now(), text="t"
    )
    assert _item(_setup(client), "phone")["ok"] is False


# --- K2: outside builder, browser, flutter ---


def test_k2_outside_follows_find(tmp_path: Path, make: Any, monkeypatch: Any) -> None:
    client, _ = make(_settings(tmp_path))
    assert _item(_setup(client), "outside")["ok"] is False
    asked: list[str] = []

    def find(name: str, _settings: Settings) -> Path | None:
        asked.append(name)
        return Path("/usr/bin/opencode") if name == "opencode" else None

    monkeypatch.setattr(outside_builder, "find", find)
    outside = _item(_setup(client), "outside")
    assert (outside["ok"], outside["todo"], outside["where"]) == (True, None, None)
    assert "opencode" in asked


def test_k2_browser_follows_its_probe(tmp_path: Path, make: Any) -> None:
    client, _ = make(_settings(tmp_path), fake_probes(browser=False))
    browser = _item(_setup(client), "browser")
    assert (browser["ok"], browser["todo"], browser["where"]) == (False, TODO_BROWSER, None)
    client2, _ = make(_settings(tmp_path / "b"), fake_probes(browser=True))
    assert _item(_setup(client2), "browser")["ok"] is True


@pytest.mark.real_probes
def test_k2_flutter_follows_flutter_env_ready(
    tmp_path: Path, make: Any, monkeypatch: pytest.MonkeyPatch
) -> None:
    from app_factory import flutter_env

    settings = _settings(tmp_path)
    missing: list[str] = ["the Flutter copy"]
    monkeypatch.setattr(flutter_env, "ready", lambda _s: list(missing))
    probes = setup_check.default_probes(settings)
    probes.flutter.run_once()
    client, _ = make(settings, probes)
    flutter = _item(_setup(client), "flutter")
    assert (flutter["ok"], flutter["todo"], flutter["where"]) == (False, TODO_FLUTTER, None)
    missing.clear()
    probes.flutter.run_once()
    assert _item(_setup(client), "flutter")["ok"] is True


NOTE_ARM64 = "Phone installs need: factory flutter setup --refresh."


@pytest.mark.parametrize(
    ("ready_json", "note"),
    [({}, NOTE_ARM64), ({"arm64": False}, NOTE_ARM64), ({"arm64": True}, None)],
    ids=["no-ready-file", "arm64-false", "arm64-true"],
)
def test_k2_flutter_true_without_arm64_has_a_note(
    tmp_path: Path,
    make: Any,
    monkeypatch: pytest.MonkeyPatch,
    ready_json: dict[str, Any],
    note: str | None,
) -> None:
    """Close-out fix 7: `flutter_env.ready` leaves out the arm64 warm build, which a phone
    install needs. The row stays true and carries a note."""
    from app_factory import flutter_env

    monkeypatch.setattr(flutter_env, "read_ready", lambda _s: dict(ready_json))
    client, _ = make(_settings(tmp_path), fake_probes(flutter=True))
    flutter = _item(_setup(client), "flutter")
    assert (flutter["ok"], flutter["todo"], flutter["note"]) == (True, None, note)


def test_k2_a_false_flutter_row_has_no_note(
    tmp_path: Path, make: Any, monkeypatch: pytest.MonkeyPatch
) -> None:
    from app_factory import flutter_env

    monkeypatch.setattr(flutter_env, "read_ready", lambda _s: {})
    client, _ = make(_settings(tmp_path), fake_probes(flutter=False))
    flutter = _item(_setup(client), "flutter")
    assert (flutter["ok"], flutter["todo"], flutter["note"]) == (False, TODO_FLUTTER, None)


# --- the pure function ---


def test_k2_token_rule_on_the_last_error_text() -> None:
    ok = setup_check.token_ok
    assert ok("401 commit: not read") is False
    assert ok("403 commit: not read") is False
    assert ok("403 commit: rate limited") is True
    assert ok("429 commit: rate limited") is True
    assert ok("404 ideas.db not found") is True
    assert ok("commit: ConnectError") is True
    assert ok(None) is True


# --- review fix 5: the key's presence only ---

LOCAL_SERVER = {
    "server": "custom",
    "base_url": "http://127.0.0.1:11434/v1",
    "builder_model": "qwen3-coder:30b",
    "light_model": "qwen3:8b",
}


def test_k2_model_custom_server_needs_no_key(
    tmp_path: Path, make: Any, monkeypatch: pytest.MonkeyPatch
) -> None:
    from app_factory import config

    settings = _settings(tmp_path, mode="live", key=False)  # no FACTORY_MODEL_API_KEY either
    client, _ = make(settings, http_transport=mock_transport(Recorder()))
    assert client.put("/settings/models", headers=AUTH, json=LOCAL_SERVER).status_code == 200

    def no_key(*_args: Any) -> Any:
        raise AssertionError("GET /setup must not pick a key")

    monkeypatch.setattr(config, "key_for", no_key)
    model = _item(_setup(client), "model")
    assert (model["ok"], model["todo"]) == (None, None)  # not refused: no test yet


def test_k2_model_unreadable_env_file_is_a_refusal(tmp_path: Path, make: Any) -> None:
    settings = _settings(tmp_path, mode="live")
    client, _ = make(settings, http_transport=mock_transport(Recorder()))
    settings.env_file.unlink()
    settings.env_file.mkdir()  # reading it now raises ValueError in config.read_env_file
    resp = client.get("/setup", headers=AUTH)
    assert resp.status_code == 200
    model = _item(resp.json(), "model")
    assert (model["ok"], model["todo"], model["where"]) == (False, TODO_REFUSED, "settings-model")
