"""M23 Task 2, second review round (11 December): each test failed before its fix.

1. recovery and roll-back touch only files the engine wrote (a manifest with hashes): a
   hand-written file under `docs/pitch/`, a look-alike user commit and an unrelated edit
   survive;
2. a reference is kept only as exactly `#id` / `url(#id)`; attribute values outside
   printable ASCII are dropped (text content keeps any character);
3. the style checks cannot backtrack for long: values are capped and tokenised;
4. pitch calls send `max_tokens`, so the reserve bounds the cost and a second call that
   could pass the cap is refused before it is made;
5. a finished job removes only older jobs' folders;
6. a recorded browser pid is killed only while it is still that Chromium process.
"""

from __future__ import annotations

import json
import os
import subprocess
import sys
import time
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pytest
from langchain_core.messages import HumanMessage

from app_factory import nodes, pitch, pitch_render, pitch_svg, scenarios
from app_factory.config import Settings
from app_factory.pitch_svg import PitchReply
from app_factory.record import process_start
from app_factory.runner import Engine
from app_factory.scripted import ScriptedModels, structured, with_usage
from apps_helpers import Harness, deliver_new, git, harness, workspace
from test_m23_pitch import GOOD, FakeRender, _draw, _engine, _head

NS = 'xmlns="http://www.w3.org/2000/svg"'


@pytest.fixture
def fake_render(monkeypatch: pytest.MonkeyPatch) -> FakeRender:
    fake = FakeRender()
    monkeypatch.setattr(pitch, "render_pages", fake)
    return fake


@pytest.fixture
def h(tmp_settings: Settings) -> Iterator[Harness]:
    out = harness(tmp_settings)
    yield out
    out.engine.close()


def _dead_drawing(engine: Engine, app_id: str) -> None:
    engine.record.append_event(
        "apps",
        "pitch",
        None,
        {"app_id": app_id, "state": "drawing", "owner": {"pid": 2**22 + 7, "start": 1}},
    )


def _files() -> dict[str, bytes]:
    return {name: name.encode() for name in pitch.FILES}


# --- 1. never touch user work ---


def test_1_a_hand_written_file_under_docs_pitch_survives_a_pitch_start(
    h: Harness, fake_render: FakeRender
) -> None:
    app_id, _ = deliver_new(h.engine)
    ws = workspace(h.engine, app_id)
    (ws / "docs/pitch").mkdir(parents=True)
    (ws / "docs/pitch/notes.md").write_text("mine\n", encoding="utf-8")
    _dead_drawing(h.engine, app_id)
    status = _draw(h.engine, app_id)
    assert (ws / "docs/pitch/notes.md").read_text(encoding="utf-8") == "mine\n"
    assert (status["state"], status["reason"]) == ("failed", pitch.APP_CHANGED)


def test_1_a_lookalike_user_commit_is_not_reset_at_start(tmp_settings: Settings) -> None:
    h = harness(tmp_settings)
    app_id, _ = deliver_new(h.engine)
    ws = workspace(h.engine, app_id)
    (ws / "docs/pitch").mkdir(parents=True)
    (ws / "docs/pitch/page1.svg").write_text("<svg>mine</svg>", encoding="utf-8")
    nodes.git(ws, "add", "docs/pitch/page1.svg")
    nodes.git(ws, "commit", "-qm", f"App Factory pitch for {app_id}")  # by hand
    mine = _head(ws)
    _dead_drawing(h.engine, app_id)
    h.engine.close()
    again = Engine(tmp_settings, models=ScriptedModels(scenarios.happy_replies()))
    try:
        assert _head(ws) == mine
        assert (ws / "docs/pitch/page1.svg").read_text(encoding="utf-8") == "<svg>mine</svg>"
    finally:
        again.close()


def test_1_an_unrelated_edit_survives_the_roll_back_of_an_unrecorded_commit(
    h: Harness, fake_render: FakeRender, monkeypatch: pytest.MonkeyPatch
) -> None:
    app_id, _ = deliver_new(h.engine)
    ws = workspace(h.engine, app_id)
    head = _head(ws)
    real = pitch._event

    def event(record: Any, app: str, state: str, **data: Any) -> int:
        if state == "ready":
            (ws / "README.md").write_text("edited by hand\n", encoding="utf-8")
            raise OSError("the record is full")
        return real(record, app, state, **data)

    monkeypatch.setattr(pitch, "_event", event)
    _draw(h.engine, app_id)
    assert _head(ws) == head
    assert (ws / "README.md").read_text(encoding="utf-8") == "edited by hand\n"
    assert not [f for f in (ws / "docs/pitch").rglob("*") if f.is_file()]
    assert git(ws, "status", "--porcelain") == "M README.md"


def test_1_a_kill_mid_write_is_put_back_from_the_manifest(
    h: Harness, fake_render: FakeRender, monkeypatch: pytest.MonkeyPatch
) -> None:
    app_id, _ = deliver_new(h.engine)
    ws = workspace(h.engine, app_id)
    store = h.engine.settings.data_dir / "pitch" / app_id / "job-1"
    moved: list[str] = []
    real_move = pitch._move_in

    def move(root: Path, rel: str, src: Path) -> None:
        if moved:
            raise KeyboardInterrupt  # killed after the first file
        moved.append(rel)
        real_move(root, rel, src)

    with monkeypatch.context() as m:
        m.setattr(pitch, "_move_in", move)
        m.setattr(pitch, "_restore_listed", lambda *a, **k: None)  # a kill restores nothing
        with pytest.raises(KeyboardInterrupt):
            pitch.commit_files(ws, app_id, _head(ws), _files(), job_dir=store)
    assert git(ws, "status", "--porcelain") != ""
    _dead_drawing(h.engine, app_id)
    status = _draw(h.engine, app_id)
    assert status["state"] == "ready", status
    assert git(ws, "status", "--porcelain") == ""


def test_1_an_unrecorded_commit_is_left_and_a_follow_up_refuses(
    tmp_settings: Settings,
) -> None:
    h = harness(tmp_settings)
    app_id, _ = deliver_new(h.engine)
    ws = workspace(h.engine, app_id)
    pitch.commit_files(ws, app_id, _head(ws), _files())  # killed before the ready event
    left = _head(ws)
    _dead_drawing(h.engine, app_id)
    h.engine.close()
    again = Engine(tmp_settings, models=ScriptedModels(scenarios.happy_replies()))
    try:
        assert _head(ws) == left
        run_id = again.start_follow_up(app_id, "add a dark mode", "feature")
        assert again.view(run_id).summary.stop_reason == nodes.WORKSPACE_CHANGED
    finally:
        again.close()


# --- 2. references and characters ---


@pytest.mark.parametrize(
    "value",
    [
        "url('#f\u00a0x')",
        "url('#f')",
        "url(&quot;#f&quot;)",
        "url('\u00a0#f')",
        "url(\u00a0#f)",
        "url( #f)",
        "url(#f )",
        "url(#f\u2003)",
        "url(#f\u200b)",
        "url(#1f)",
        "url(#" + "a" * 70 + ")",
    ],
)
def test_2_only_an_exact_local_url_is_kept(value: str) -> None:
    out = pitch_svg.clean_svg(
        f'<svg {NS}><rect width="1" height="1" filter="{value}" fill="url(#ok)"/></svg>'
    )
    assert "filter=" not in out
    assert 'fill="url(#ok)"' in out


def test_2_values_outside_printable_ascii_are_dropped_text_is_kept() -> None:
    out = pitch_svg.clean_svg(
        f'<svg {NS}><rect width="1" height="1" fill="re\u00a0d" stroke="#fff"/>'
        '<use href="#a\u2002"/><text font-family="Café">Café \u2013 ✓'
        "<tspan>ü</tspan></text><title>Té</title></svg>"
    )
    assert "fill=" not in out and 'stroke="#fff"' in out and "href" not in out
    assert "font-family" not in out
    assert "Café \u2013 ✓" in out and "ü</tspan>" in out


# --- 3. no catastrophic backtracking ---


@pytest.mark.parametrize(
    "attr",
    [
        'stroke-width="' + "1" * 10_000 + '"',
        'style="stroke-width:' + "1" * 10_000 + '"',
        'style="stroke-width:' + "1" * 400 + '!"',
        'style="font-family:' + "a1" * 200 + '!"',
    ],
    ids=["attribute", "style", "style-punct", "style-word"],
)
def test_3_a_long_value_is_rejected_quickly(attr: str) -> None:
    started = time.perf_counter()
    out = pitch_svg.clean_svg(f'<svg {NS}><rect width="1" height="1" {attr}/></svg>')
    assert time.perf_counter() - started < 0.1
    assert "stroke-width" not in out and "font-family" not in out


# --- 4. the reserve bounds the cost ---


def test_4_pitch_calls_send_max_tokens() -> None:
    from langchain_anthropic import ChatAnthropic
    from langchain_openai import ChatOpenAI

    openai_model = ChatOpenAI(model="x", api_key="k", base_url="http://127.0.0.1:9/v1")  # type: ignore[arg-type]
    bounded = pitch.bounded(openai_model)
    payload = bounded._get_request_payload([HumanMessage("hi")])
    assert pitch.MAX_OUTPUT_TOKENS in (
        payload.get("max_tokens"),
        payload.get("max_completion_tokens"),
    )
    claude = ChatAnthropic(model="claude-sonnet-5-5", api_key="k")  # type: ignore[arg-type]
    assert pitch.bounded(claude).max_tokens == pitch.MAX_OUTPUT_TOKENS
    assert pitch.reserve_for(bounded, [HumanMessage("hi")]) == pitch.reserve_for(
        openai_model.model_copy(update={"max_tokens": pitch.MAX_OUTPUT_TOKENS}),
        [HumanMessage("hi")],
    )


SONNET = "anthropic/claude-sonnet-5.5"


def test_4_a_second_call_that_could_pass_the_cap_is_refused_before_it_is_made(
    tmp_settings: Settings, fake_render: FakeRender
) -> None:
    import dataclasses

    # consistent with the price and the bound: 1,000 input and 20,000 output tokens
    settings = dataclasses.replace(tmp_settings, pitch_max_usd=0.40)
    replies = scenarios.happy_replies()
    replies["pitch"] = with_usage(structured(PitchReply, GOOD), 1000, 20_000)
    engine = _engine(settings, replies, pitch=SONNET)
    try:
        app_id, run_id = deliver_new(engine)
        ws = workspace(engine, app_id)
        head = _head(ws)
        status = _draw(engine, app_id)
        assert (status["state"], status["reason"]) == ("failed", pitch.CAP_COST)
        rows = [c for c in engine.record.model_calls(run_id) if c["stage"] == "pitch"]
        assert len(rows) == 1  # the revise was never sent
        assert rows[0]["cost_usd"] <= pitch.reserve_for(
            engine.models("pitch", "builder"), pitch.draw_messages(_facts(engine, app_id))
        )
        assert _head(ws) == head
    finally:
        engine.close()


def _facts(engine: Engine, app_id: str) -> pitch.Facts:
    app = engine.record.app(app_id)
    assert app is not None
    return pitch.gather(engine, app)


# --- 5. old jobs only ---


def test_5_a_finished_job_removes_only_older_job_folders(
    h: Harness, fake_render: FakeRender
) -> None:
    app_id, _ = deliver_new(h.engine)
    store = h.engine.settings.data_dir / "pitch" / app_id
    (store / "job-1").mkdir(parents=True)
    (store / "job-999999").mkdir(parents=True)  # a newer job of another engine
    assert _draw(h.engine, app_id)["state"] == "ready"
    assert not (store / "job-1").exists()
    assert (store / "job-999999").exists()


# --- 6. pid reuse ---

FAKE_CHROME = ["bash", "-c", "exec -a headless_shell sleep 300"]


def _proc(argv: list[str]) -> subprocess.Popen[bytes]:
    proc = subprocess.Popen(argv, start_new_session=True)
    deadline = time.monotonic() + 5
    while time.monotonic() < deadline:
        cmd = Path(f"/proc/{proc.pid}/cmdline").read_bytes()
        if b"bash" not in cmd:
            break
        time.sleep(0.02)
    return proc


def _write(folder: Path, procs: list[dict[str, int]], pgids: list[dict[str, int]]) -> None:
    folder.mkdir(parents=True, exist_ok=True)
    (folder / "browser.json").write_text(json.dumps({"procs": procs, "pgids": pgids}))


def test_6_a_recorded_pid_is_killed_only_while_it_is_that_browser(tmp_path: Path) -> None:
    chrome = _proc(FAKE_CHROME)
    other = _proc(["sleep", "300"])  # a reused pid: not a browser
    stale = _proc(FAKE_CHROME)  # a browser, but not the one recorded (start time)
    try:
        start = process_start(chrome.pid)
        assert start is not None
        _write(
            tmp_path / "r",
            [
                {"pid": chrome.pid, "start": start},
                {"pid": other.pid, "start": int(process_start(other.pid) or 0)},
                {"pid": stale.pid, "start": 1},
            ],
            [
                {"pgid": other.pid, "start": int(process_start(other.pid) or 0)},
                {"pgid": stale.pid, "start": 1},
            ],
        )
        pitch._kill_browser(tmp_path / "r")
        assert chrome.wait(timeout=5) is not None
        time.sleep(0.2)
        assert other.poll() is None and stale.poll() is None
    finally:
        for p in (chrome, other, stale):
            p.kill()
            p.wait()


def test_6_the_renderers_record_names_only_browser_processes() -> None:
    chrome = _proc(FAKE_CHROME)
    other = _proc(["sleep", "300"])
    try:
        assert pitch_render.is_browser(chrome.pid, process_start(chrome.pid))
        assert not pitch_render.is_browser(other.pid, process_start(other.pid))
        assert not pitch_render.is_browser(chrome.pid, 1)
    finally:
        for p in (chrome, other):
            p.kill()
            p.wait()


_ = (os, sys)
