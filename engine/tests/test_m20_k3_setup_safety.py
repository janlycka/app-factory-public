"""K3, K4 (M20; ADR-023 sections 1 and 3, hard rules 7 and 9).

K3: `GET /setup` makes no model call and starts no program while answering; it answers 401
without the token; no value holds the GitHub token, a key or the API token (canaries are
searched for in the whole body).

K4: the browser probe is a child process started with `config.child_env()` (a canary key in
the engine's environment is absent from the child's), in its own session; its process group
is killed at the deadline and a hang is false. The route never waits for a probe. A false
outcome is probed again on `GET /setup` after 30 s, never two at once; a true one is not.

Offline: the scripted model or a mock transport, a fake GitHub, fake probe commands; one
test runs the real probe (Chromium, no network)."""

from __future__ import annotations

import json
import os
import subprocess
import sys
import threading
import time
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import httpx
import pytest
from fastapi.testclient import TestClient

from app_factory import api, graph, outside_builder, setup_check
from app_factory.config import Settings
from app_factory.ideas import GitHubIdeasSource
from app_factory.runner import Engine
from ideas_fixtures import REPO, FakeGitHub, row
from stub_openai import Recorder, mock_transport

TOKEN = "canary-api-token-" + "a" * 30
AUTH = {"Authorization": f"Bearer {TOKEN}"}
OR_KEY = "sk-or-v1-canary-openrouter-key"
CUSTOM_KEY = "canary-custom-model-key"
GH_TOKEN = "github_pat_canary_token_0123456789"
CANARIES = (OR_KEY, CUSTOM_KEY, GH_TOKEN, TOKEN)


def _settings(tmp_path: Path, mode: str = "scripted", **extra: str) -> Settings:
    env_file = tmp_path / "keys.env"
    env_file.write_text(
        f"OPENROUTER_API_KEY={OR_KEY}\nFACTORY_MODEL_API_KEY={CUSTOM_KEY}\n"
        f"GITHUB_TOKEN={GH_TOKEN}\n"
    )
    return Settings.from_env(
        {
            "FACTORY_DATA_DIR": str(tmp_path / "data"),
            "FACTORY_ENV_FILE": str(env_file),
            "FACTORY_MODE": mode,
            **extra,
        }
    )


@pytest.fixture
def engines() -> Iterator[list[Engine]]:
    made: list[Engine] = []
    yield made
    for e in made:
        e.close()


def _client(
    engine: Engine, probes: setup_check.Probes | None = None
) -> tuple[TestClient, setup_check.SetupService]:
    service = setup_check.service_for(engine, probes or setup_check.default_probes(engine.settings))
    assert service is not None
    app = api.create_app(
        engine, engine.record, TOKEN, graph.graph_description(), mode=engine.settings.mode,
        setup=service,
    )  # fmt: skip
    return TestClient(app), service


@pytest.fixture(autouse=True)
def _no_outside_builder(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(outside_builder, "find", lambda _name, _settings: None)


# --- K3 ---


def test_k3_needs_the_token(tmp_path: Path, engines: list[Engine]) -> None:
    engine = Engine(_settings(tmp_path))
    engines.append(engine)
    client, _ = _client(engine)
    assert client.get("/setup").status_code == 401
    assert client.get("/setup", headers={"Authorization": "Bearer wrong"}).status_code == 401
    assert client.get("/setup", headers=AUTH).status_code == 200


def test_k3_no_model_call_in_scripted_mode(tmp_path: Path, engines: list[Engine]) -> None:
    engine = Engine(_settings(tmp_path))
    engines.append(engine)
    client, _ = _client(engine)
    models: Any = engine.models
    before = len(models.calls)
    for _ in range(3):
        assert client.get("/setup", headers=AUTH).status_code == 200
    assert len(models.calls) == before
    assert engine.record.model_calls("settings-test") == []


def test_k3_no_model_call_in_live_mode(tmp_path: Path, engines: list[Engine]) -> None:
    rec = Recorder()
    engine = Engine(_settings(tmp_path, "live"), http_transport=mock_transport(rec))
    engines.append(engine)
    client, _ = _client(engine)
    for _ in range(3):
        assert client.get("/setup", headers=AUTH).status_code == 200
    assert rec.seen == []
    assert engine.record.model_calls("settings-test") == []


def test_k3_starts_no_program_while_answering(
    tmp_path: Path, engines: list[Engine], monkeypatch: pytest.MonkeyPatch
) -> None:
    engine = Engine(_settings(tmp_path))
    engines.append(engine)
    # one probe true, one false but probed just now: neither is due again
    clock = [100.0]
    probes = setup_check.Probes(
        browser=setup_check.Probe(lambda: True, clock=lambda: clock[0]),
        flutter=setup_check.Probe(lambda: False, clock=lambda: clock[0]),
    )
    probes.browser.run_once()
    probes.flutter.run_once()
    client, _ = _client(engine, probes)
    started: list[Any] = []

    def refuse(*args: Any, **kwargs: Any) -> Any:
        started.append(args)
        raise AssertionError("a program was started")

    monkeypatch.setattr(subprocess, "Popen", refuse)
    monkeypatch.setattr(subprocess, "run", refuse)
    monkeypatch.setattr(os, "posix_spawn", refuse)
    monkeypatch.setattr(os, "fork", refuse)
    resp = client.get("/setup", headers=AUTH)
    assert resp.status_code == 200
    assert started == []


def test_k3_no_canary_in_the_body(
    tmp_path: Path, engines: list[Engine], monkeypatch: pytest.MonkeyPatch
) -> None:
    for name, value in [
        ("OPENROUTER_API_KEY", OR_KEY),
        ("FACTORY_MODEL_API_KEY", CUSTOM_KEY),
        ("GITHUB_TOKEN", GH_TOKEN),
        ("FACTORY_API_TOKEN", TOKEN),
    ]:
        monkeypatch.setenv(name, value)
    fake = FakeGitHub()
    fake.commit([row(1)])
    # a 401 that echoes the token: the route still shows only the status and fixed words
    fake.override = lambda _req: httpx.Response(401, json={"message": f"bad {GH_TOKEN}"})
    settings = _settings(tmp_path, "live", FACTORY_IDEAS_REPO=REPO)
    rec = Recorder()
    engine = Engine(
        settings,
        http_transport=mock_transport(rec, status=401),
        ideas_source=GitHubIdeasSource(REPO, GH_TOKEN, transport=fake.transport()),
    )
    engines.append(engine)
    client, _ = _client(engine)
    engine.ideas.poll()
    client.post("/settings/models/test", headers=AUTH)
    resp = client.get("/setup", headers=AUTH)
    assert resp.status_code == 200
    for canary in CANARIES:
        assert canary not in resp.text
    oks = {i["id"]: i["ok"] for i in resp.json()["items"]}
    assert (oks["model"], oks["ideas"], oks["token"]) == (False, False, False)


# --- K4: the browser probe's child ---

ENV_DUMP = (
    "import json, os, sys\n"
    "json.dump({'env': dict(os.environ), 'sid': os.getsid(0), 'pid': os.getpid()},"
    " open(sys.argv[1], 'w'))\n"
    "print(json.dumps({'ok': True}))\n"
)


def test_k4_default_command_is_python_dash_p_dash_m() -> None:
    assert setup_check.BrowserProbe().command() == [
        sys.executable,
        "-P",
        "-m",
        "app_factory.setup_check",
    ]
    assert setup_check.PROBE_SECONDS == 30.0
    assert setup_check.SPACING_SECONDS == 5.0  # close-out fix 3: was 30


def test_k4_child_env_has_no_key_and_its_own_session(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("CANARY_API_KEY", "canary-value-1")
    monkeypatch.setenv("GITHUB_TOKEN", GH_TOKEN)
    monkeypatch.setenv("OPENROUTER_API_KEY", OR_KEY)
    monkeypatch.setenv("FACTORY_API_TOKEN", TOKEN)
    out = tmp_path / "env.json"
    probe = setup_check.BrowserProbe(argv=[sys.executable, "-c", ENV_DUMP, str(out)])
    assert probe() is True
    seen = json.loads(out.read_text())
    for name in ("CANARY_API_KEY", "GITHUB_TOKEN", "OPENROUTER_API_KEY", "FACTORY_API_TOKEN"):
        assert name not in seen["env"]
    text = json.dumps(seen["env"])
    for canary in (*CANARIES, "canary-value-1"):
        assert canary not in text
    assert seen["sid"] == seen["pid"]  # a session of its own


def test_k4_a_child_that_says_nothing_is_false(tmp_path: Path) -> None:
    probe = setup_check.BrowserProbe(argv=[sys.executable, "-c", "pass"])
    assert probe() is False
    probe = setup_check.BrowserProbe(argv=[sys.executable, "-c", "print('{\"ok\": false}')"])
    assert probe() is False


HANG = (
    "import subprocess, sys, time\n"
    "kid = subprocess.Popen([sys.executable, '-c', 'import time; time.sleep(120)'])\n"
    "open(sys.argv[1], 'w').write(str(kid.pid))\n"
    "time.sleep(120)\n"
)


def _gone(pid: int) -> bool:
    try:
        state = Path(f"/proc/{pid}/stat").read_text().rsplit(")", 1)[1].split()[0]
    except (OSError, IndexError):
        return True
    return state == "Z"


def test_k4_a_hang_is_killed_with_its_group_and_is_false(tmp_path: Path) -> None:
    pid_file = tmp_path / "kid.pid"
    probe = setup_check.BrowserProbe(argv=[sys.executable, "-c", HANG, str(pid_file)], seconds=1.5)
    started = time.monotonic()
    assert probe() is False
    assert time.monotonic() - started < 15
    kid = int(pid_file.read_text())
    deadline = time.monotonic() + 5
    while not _gone(kid) and time.monotonic() < deadline:
        time.sleep(0.05)
    assert _gone(kid), "the probe's grandchild outlived the deadline"


@pytest.mark.browser
@pytest.mark.real_probes
def test_k4_the_real_probe_child_renders_a_page_in_chromium() -> None:
    """The default command (`python -P -m app_factory.setup_check`) launches Chromium,
    renders one line offline and says ok. The child's environment is checked in
    `test_k4_child_env_has_no_key_and_its_own_session`."""
    assert setup_check.BrowserProbe()() is True


def test_k4_a_hang_shows_as_false_on_the_route(tmp_path: Path, engines: list[Engine]) -> None:
    engine = Engine(_settings(tmp_path))
    engines.append(engine)
    hang = setup_check.BrowserProbe(
        argv=[sys.executable, "-c", HANG, str(tmp_path / "kid.pid")], seconds=1.0
    )
    probes = setup_check.Probes(
        browser=setup_check.Probe(hang), flutter=setup_check.Probe(lambda: True)
    )
    probes.browser.run_once()
    client, _ = _client(engine, probes)
    body = client.get("/setup", headers=AUTH).json()
    browser = next(i for i in body["items"] if i["id"] == "browser")
    assert browser["ok"] is False


# --- K4: when probes run ---


class Gate:
    """A probe function that waits until released, counting its calls."""

    def __init__(self, result: bool = False) -> None:
        self.release = threading.Event()
        self.calls = 0
        self.result = result
        self.lock = threading.Lock()

    def __call__(self) -> bool:
        with self.lock:
            self.calls += 1
        self.release.wait(10)
        return self.result


def test_k4_probes_start_at_engine_start_and_the_route_never_waits(
    tmp_path: Path, engines: list[Engine]
) -> None:
    engine = Engine(_settings(tmp_path))
    engines.append(engine)
    browser, flutter = Gate(True), Gate(True)
    probes = setup_check.Probes(
        browser=setup_check.Probe(browser), flutter=setup_check.Probe(flutter)
    )
    service = setup_check.service_for(engine, probes)
    app = api.create_app(engine, engine.record, TOKEN, graph.graph_description(), setup=service)
    try:
        with TestClient(app) as client:
            deadline = time.monotonic() + 5
            while (browser.calls, flutter.calls) != (1, 1) and time.monotonic() < deadline:
                time.sleep(0.01)
            assert (browser.calls, flutter.calls) == (1, 1)  # started at engine start
            started = time.monotonic()
            body = client.get("/setup", headers=AUTH).json()
            assert time.monotonic() - started < 2  # the probes are still waiting
            oks = {i["id"]: i["ok"] for i in body["items"]}
            assert (oks["browser"], oks["flutter"]) == (None, None)
            browser.release.set()
            flutter.release.set()
            probes.browser.join(5)
            probes.flutter.join(5)
            body = client.get("/setup", headers=AUTH).json()
            oks = {i["id"]: i["ok"] for i in body["items"]}
            assert (oks["browser"], oks["flutter"]) == (True, True)
    finally:
        browser.release.set()
        flutter.release.set()


def test_k4_a_false_outcome_is_probed_again_after_5_s_never_two_at_once() -> None:
    now = [0.0]
    gate = Gate(False)
    gate.release.set()
    probe = setup_check.Probe(gate, clock=lambda: now[0])
    probe.run_once()
    assert (probe.outcome, gate.calls) == (False, 1)
    now[0] = 4.0
    assert probe.again() is False
    assert gate.calls == 1
    now[0] = 5.0
    gate.release.clear()
    assert probe.again() is True  # starts in the background
    deadline = time.monotonic() + 5
    while gate.calls < 2 and time.monotonic() < deadline:
        time.sleep(0.01)
    assert gate.calls == 2
    now[0] = 100.0
    assert probe.again() is False  # one is running: never two at once
    assert probe.start() is False
    gate.release.set()
    probe.join(5)
    assert gate.calls == 2
    assert probe.outcome is False
    now[0] = 104.0  # 5 s from when the last one finished, not started
    assert probe.again() is False
    now[0] = 105.0
    assert probe.again() is True
    probe.join(5)
    assert gate.calls == 3


def test_k4_a_true_outcome_is_not_probed_again() -> None:
    now = [0.0]
    gate = Gate(True)
    gate.release.set()
    probe = setup_check.Probe(gate, clock=lambda: now[0])
    probe.run_once()
    now[0] = 1000.0
    assert probe.again() is False
    assert gate.calls == 1
    assert probe.outcome is True


def test_k4_the_route_probes_a_false_outcome_again(tmp_path: Path, engines: list[Engine]) -> None:
    engine = Engine(_settings(tmp_path))
    engines.append(engine)
    now = [0.0]
    browser = Gate(False)
    browser.release.set()
    flutter = Gate(True)
    flutter.release.set()
    probes = setup_check.Probes(
        browser=setup_check.Probe(browser, clock=lambda: now[0]),
        flutter=setup_check.Probe(flutter, clock=lambda: now[0]),
    )
    probes.browser.run_once()
    probes.flutter.run_once()
    client, _ = _client(engine, probes)
    client.get("/setup", headers=AUTH)
    assert (browser.calls, flutter.calls) == (1, 1)
    now[0] = 31.0
    browser.result = True
    client.get("/setup", headers=AUTH)
    probes.browser.join(5)
    assert (browser.calls, flutter.calls) == (2, 1)
    body = client.get("/setup", headers=AUTH).json()
    assert next(i for i in body["items"] if i["id"] == "browser")["ok"] is True


def test_k4_refresh_after_the_probe_turned_true_shows_null_then_true(
    tmp_path: Path, engines: list[Engine]
) -> None:
    """Close-out fix 3: the route starts a due probe before it reads the facts, and a probe
    that is running is null; so a Refresh after a fix never shows the old false."""
    engine = Engine(_settings(tmp_path))
    engines.append(engine)
    now = [0.0]
    browser = Gate(False)
    browser.release.set()
    probes = setup_check.Probes(
        browser=setup_check.Probe(browser, clock=lambda: now[0]),
        flutter=setup_check.Probe(lambda: True, clock=lambda: now[0]),
    )
    probes.browser.run_once()
    probes.flutter.run_once()
    client, _ = _client(engine, probes)
    oks = {i["id"]: i["ok"] for i in client.get("/setup", headers=AUTH).json()["items"]}
    assert oks["browser"] is False  # not due yet: the last outcome
    # Chromium is installed now; Refresh 5 s after the last probe ended
    browser.result = True
    browser.release.clear()
    now[0] = 5.0
    try:
        body = client.get("/setup", headers=AUTH).json()
        item = next(i for i in body["items"] if i["id"] == "browser")
        assert (item["ok"], item["todo"]) == (None, None)
        assert body["complete"] is False
    finally:
        browser.release.set()
        probes.browser.join(5)
    body = client.get("/setup", headers=AUTH).json()
    assert next(i for i in body["items"] if i["id"] == "browser")["ok"] is True
    assert browser.calls == 2


# --- K4: a stop at engine stop (review fix 1) ---

SLEEPER = "import os, sys, time\nopen(sys.argv[1], 'w').write(str(os.getpid()))\ntime.sleep(60)\n"


def _wait_gone(pid: int, seconds: float = 5.0) -> bool:
    deadline = time.monotonic() + seconds
    while not _gone(pid) and time.monotonic() < deadline:
        time.sleep(0.05)
    return _gone(pid)


def test_k4_a_stop_at_once_after_start_leaves_no_child_and_no_outcome(tmp_path: Path) -> None:
    pid_file = tmp_path / "child.pid"
    browser = setup_check.BrowserProbe(argv=[sys.executable, "-c", SLEEPER, str(pid_file)])
    flutter_gate = Gate(True)
    probes = setup_check.Probes(
        browser=setup_check.Probe(browser), flutter=setup_check.Probe(flutter_gate)
    )
    probes.start()
    probes.stop()
    flutter_gate.release.set()
    probes.browser.join(5)
    probes.flutter.join(5)
    time.sleep(0.3)
    if pid_file.exists():
        assert _wait_gone(int(pid_file.read_text())), "the probe's child outlived the stop"
    assert probes.browser.outcome is None
    assert probes.flutter.outcome is None  # finished after the stop: not recorded
    assert probes.browser.start() is False  # stopped for good
    probes.browser.outcome = False
    probes.browser.finished_at = -1000.0
    assert probes.browser.again() is False


def test_k4_a_stop_kills_a_running_child(tmp_path: Path) -> None:
    pid_file = tmp_path / "child.pid"
    browser = setup_check.BrowserProbe(argv=[sys.executable, "-c", SLEEPER, str(pid_file)])
    probes = setup_check.Probes(
        browser=setup_check.Probe(browser), flutter=setup_check.Probe(lambda: True)
    )
    probes.browser.start()
    deadline = time.monotonic() + 10
    while not pid_file.exists() and time.monotonic() < deadline:
        time.sleep(0.02)
    pid = int(pid_file.read_text())
    started = time.monotonic()
    probes.stop()
    assert _wait_gone(pid)
    assert time.monotonic() - started < 5
    probes.browser.join(5)
    assert probes.browser.outcome is None


def test_k4_a_stopped_browser_probe_starts_no_child(tmp_path: Path) -> None:
    pid_file = tmp_path / "child.pid"
    browser = setup_check.BrowserProbe(argv=[sys.executable, "-c", SLEEPER, str(pid_file)])
    browser.stop()
    assert browser() is False
    time.sleep(0.3)
    assert not pid_file.exists()


# --- the suite's own probes (review fix 2) ---


def test_default_probes_are_inert_in_tests(
    tmp_path: Path, engines: list[Engine], monkeypatch: pytest.MonkeyPatch
) -> None:
    """conftest's autouse fixture: an app whose lifespan runs (as in older tests that use
    `with TestClient(app)`) starts no Chromium and no bwrap."""
    engine = Engine(_settings(tmp_path))
    engines.append(engine)
    started: list[Any] = []
    real_popen = subprocess.Popen

    def record(*args: Any, **kwargs: Any) -> Any:
        started.append(args)
        return real_popen(*args, **kwargs)

    monkeypatch.setattr(subprocess, "Popen", record)
    app = api.create_app(engine, engine.record, TOKEN, graph.graph_description())
    with TestClient(app) as client:
        body = client.get("/setup", headers=AUTH).json()
        time.sleep(0.3)
    oks = {i["id"]: i["ok"] for i in body["items"]}
    assert (oks["browser"], oks["flutter"]) == (None, None)
    assert started == []


def test_k4_a_reprobe_started_by_the_route_runs_in_the_background(
    tmp_path: Path, engines: list[Engine]
) -> None:
    engine = Engine(_settings(tmp_path))
    engines.append(engine)
    now = [0.0]
    browser = Gate(False)
    browser.release.set()
    probes = setup_check.Probes(
        browser=setup_check.Probe(browser, clock=lambda: now[0]),
        flutter=setup_check.Probe(lambda: True, clock=lambda: now[0]),
    )
    probes.browser.run_once()
    probes.flutter.run_once()
    browser.release.clear()  # the re-probe will wait until released
    now[0] = 31.0  # due again
    client, _ = _client(engine, probes)
    try:
        started = time.monotonic()
        resp = client.get("/setup", headers=AUTH)
        assert time.monotonic() - started < 2
        browser_item = next(i for i in resp.json()["items"] if i["id"] == "browser")
        assert browser_item["ok"] is None  # running (close-out fix 3)
        deadline = time.monotonic() + 5
        while browser.calls < 2 and time.monotonic() < deadline:
            time.sleep(0.01)
        assert browser.calls == 2  # the re-probe did start, and is still waiting
        assert probes.browser.outcome is False
    finally:
        browser.release.set()
        probes.browser.join(5)


# --- review fix 6: only the last line of stdout counts ---


def test_k4_ok_only_on_the_last_line() -> None:
    said = setup_check._said_ok  # pyright: ignore[reportPrivateUsage]
    assert said('{"ok": true}\n') is True
    assert said('noise\n{"ok": true}\n') is True
    assert said('{"ok": true}\nnoise\n') is False
    assert said('{"ok": true}\n{"ok": false}\n') is False
    assert said("") is False
    lines = 'print(\'{"ok": true}\'); print("later")'
    assert setup_check.BrowserProbe(argv=[sys.executable, "-c", lines])() is False
    failing = "import sys; print('{\"ok\": true}'); sys.exit(1)"
    assert setup_check.BrowserProbe(argv=[sys.executable, "-c", failing])() is False
