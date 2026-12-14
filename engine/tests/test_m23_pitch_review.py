"""M23 Task 2, review fixes (two reviews of the pitch, 11 December): each test failed before
its fix.

1. the cleaner allow-lists `style` declarations and drops escapes, `image-set`,
   `cross-fade`, `@`, `expression` and outside `url()` in every attribute (rule 6);
2. publish and install accept the delivered commit with only recorded pitch commits on top;
3. only pitch commits the record names are accepted, not look-alikes;
4. each call reserves its worst case first, and a pitch over its cap is not committed;
5. a pitch call reserves a row before the provider, as the taste stages' calls do;
6. the time cap is checked again right before the commit;
7. a pitch killed while writing, or after its commit, leaves nothing that blocks the app;
8. a hung renderer's browser does not outlive it;
9. the state check and start hold a file lock per app; each job renders in its own folder.

Offline: the scripted model; a fake renderer unless marked `browser`.
"""

from __future__ import annotations

import dataclasses
import fcntl
import json
import os
import subprocess
import sys
import threading
import time
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pytest
from langchain_core.messages import AIMessage

from app_factory import models, nodes, pitch, pitch_svg, scenarios
from app_factory.config import Settings
from app_factory.errors import NotApprovedError
from app_factory.pitch_svg import SCRIPTED_PAGE1, SCRIPTED_PAGE2, PitchReply
from app_factory.plugs import FakePublisher
from app_factory.record import Record
from app_factory.runner import Engine
from app_factory.scripted import ScriptedModels, structured, with_usage
from apps_helpers import Harness, deliver_new, git, harness, join, workspace
from test_m23_pitch import GOOD, FakeRender, _draw, _engine, _head

NS = 'xmlns="http://www.w3.org/2000/svg"'
U = "http://127.0.0.1:9"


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


# --- 1. the cleaner (the reviewer's probes, pitch-probes/svg1.py) ---

PROBES = {
    "root_imageset": f"<svg {NS} style=\"background-image:image-set('{U}/root.png' 1x)\">"
    '<rect width="10" height="10"/></svg>',
    "webkit_imageset": f'<svg {NS}><rect width="10" height="10"'
    f" style=\"mask-image:-webkit-image-set('{U}/mask.png' 1x)\"/></svg>",
    "cursor_imageset": f'<svg {NS}><rect width="10" height="10"'
    f" style=\"cursor:image-set('{U}/cur.png' 1x), auto\"/></svg>",
    "cross_fade": f'<svg {NS}><rect width="10" height="10"'
    f" style=\"fill:cross-fade('{U}/a.png', red 50%)\"/></svg>",
    "esc_fill": f'<svg {NS}><rect width="10" height="10" fill="u\\72l({U}/f.svg#p)"/></svg>',
    "esc_filter": f'<svg {NS}><rect width="10" height="10" filter="u\\72l({U}/f.svg#f)"/></svg>',
    "entity_backslash": f'<svg {NS}><rect width="10" height="10" fill="u&#92;72l({U}/f)"/></svg>',
    "at_rule": f'<svg {NS}><rect width="10" height="10" font-family="@import x"/></svg>',
    "expression": f'<svg {NS}><rect width="10" height="10" fill="expression(alert(1))"/></svg>',
    "style_url": f'<svg {NS}><rect width="10" height="10" style="fill:url({U}/g)"/></svg>',
}


@pytest.mark.parametrize("name", sorted(PROBES))
def test_1_no_outside_reference_survives(name: str) -> None:
    out = pitch_svg.clean_svg(PROBES[name])
    for bad in ("127.0.0.1", "image-set", "cross-fade", "\\", "@", "expression"):
        assert bad not in out, (name, out)
    assert "<rect" in out


def test_1_style_keeps_only_listed_properties_with_plain_values() -> None:
    style = (
        "fill: #2f6fde; stroke-width: 2px; cursor: pointer; mask-image: url(#m);"
        " font-family: 'Noto Sans', sans-serif; opacity: .5; stroke: url(#g);"
        " behavior: x; fill-opacity: 50%"
    )
    out = pitch_svg.clean_svg(f'<svg {NS}><rect width="1" height="1" style="{style}"/></svg>')
    kept = out.split('style="')[1].split('"')[0]
    assert kept == (
        "fill: #2f6fde; stroke-width: 2px; font-family: &#x27;Noto Sans&#x27;, sans-serif;"
        " opacity: .5; stroke: url(#g); fill-opacity: 50%"
    )
    none_left = pitch_svg.clean_svg(f'<svg {NS}><rect width="1" style="cursor: pointer"/></svg>')
    assert "style=" not in none_left


# --- 2. publish and install after a pitch ---


def test_2_publish_after_a_pitch_is_allowed_and_after_a_hand_commit_refused(
    h: Harness, fake_render: FakeRender
) -> None:
    app_id, run_id = deliver_new(h.engine)
    assert _draw(h.engine, app_id)["state"] == "ready"
    h.engine.approve_publish(run_id, "t")
    h.engine.publish(run_id)
    publisher = h.engine.plugs.publisher
    assert isinstance(publisher, FakePublisher) and len(publisher.calls) == 1
    ws = workspace(h.engine, app_id)
    (ws / "index.html").write_text("<p>by hand</p>\n", encoding="utf-8")
    git(ws, "commit", "-qam", "by hand")
    with pytest.raises(NotApprovedError):
        h.engine.publish(run_id)
    assert len(publisher.calls) == 1


def test_2_install_after_a_pitch_is_allowed(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from fastapi.testclient import TestClient

    from app_factory import api, graph
    from devices_fakes import arm64_ready, phone_run, user_adb

    run = phone_run(tmp_path, monkeypatch, deliver=True)
    try:
        arm64_ready(run.m)
        user_adb(tmp_path, monkeypatch, {"devices": []})
        app_id = run.engine.record.app_of(run.run_id)
        assert app_id is not None
        commit = pitch.commit_files(
            run.ws, app_id, str(run.engine.record.commit_of(run.run_id)), _files()
        )
        pitch._event(run.engine.record, app_id, "ready", commit=commit, opened=False)
        e = run.engine
        client = TestClient(api.create_app(e, e.record, "t" * 40, graph.graph_description()))
        auth = {"Authorization": "Bearer " + "t" * 40}
        assert client.get("/devices", headers=auth).status_code == 200
        resp = client.post(
            f"/runs/{run.run_id}/install", headers=auth, json={"device": "factory-test"}
        )
        assert resp.status_code == 200, resp.text
        assert resp.json()["status"] == "installed"
    finally:
        from app_factory import flutter_device

        flutter_device.recover_all(run.m.settings)
        run.engine.close()


def _files() -> dict[str, bytes]:
    return {name: name.encode() for name in pitch.FILES}


# --- 3. look-alike commits ---


def test_3_a_lookalike_pitch_commit_is_not_accepted(h: Harness, fake_render: FakeRender) -> None:
    app_id, _run_id = deliver_new(h.engine)
    ws = workspace(h.engine, app_id)
    head = _head(ws)
    (ws / "docs/pitch").mkdir(parents=True)
    (ws / "docs/pitch/page1.svg").write_text("<svg>anything</svg>", encoding="utf-8")
    # the factory's identity and the right subject, but the engine never made it
    nodes.git(ws, "add", "docs/pitch/page1.svg")
    nodes.git(ws, "commit", "-qm", f"App Factory pitch for {app_id}")
    recorded = pitch.pitch_commits(h.engine.record, app_id)
    assert pitch.follow_up_head(ws, head, recorded) == head
    follow = h.engine.start_follow_up(app_id, "add a dark mode", "feature")
    assert h.engine.view(follow).summary.stop_reason == nodes.WORKSPACE_CHANGED
    assert not pitch.at_delivered(ws, head, h.engine.record, app_id)


# --- 4. the cost cap with a reservation ---


def test_4_backstop_a_cost_reported_above_the_reserve_is_not_committed(
    tmp_settings: Settings, fake_render: FakeRender
) -> None:
    replies = scenarios.happy_replies()
    replies["pitch"] = with_usage(structured(PitchReply, GOOD), 1000, 500, reported_cost_usd=0.30)
    # the cap these cases were written for (the default rose to 1.50 at integration)
    tmp_settings = dataclasses.replace(tmp_settings, pitch_max_usd=0.50)
    engine = _engine(tmp_settings, replies, pitch=scenarios.PRICED_MODEL_ID)
    try:
        app_id, _run_id = deliver_new(engine)
        ws = workspace(engine, app_id)
        head = _head(ws)
        status = _draw(engine, app_id)
        assert (status["state"], status["reason"]) == ("failed", pitch.CAP_COST)
        assert _head(ws) == head
    finally:
        engine.close()


def test_4_an_unknown_cost_draw_reserves_the_worst_case_and_blocks_the_revise(
    tmp_settings: Settings, fake_render: FakeRender
) -> None:
    # the cap these cases were written for (the default rose to 1.50 at integration)
    tmp_settings = dataclasses.replace(tmp_settings, pitch_max_usd=0.50)
    engine = _engine(tmp_settings, scenarios.happy_replies(), pitch=scenarios.PRICED_MODEL_ID)
    try:
        app_id, run_id = deliver_new(engine)
        status = _draw(engine, app_id)
        assert (status["state"], status["reason"]) == ("failed", pitch.CAP_COST)
        rows = [c for c in engine.record.model_calls(run_id) if c["stage"] == "pitch"]
        assert len(rows) == 1  # the revise was refused before the provider
    finally:
        engine.close()


def test_4_a_local_server_at_zero_cost_reserves_nothing(
    tmp_settings: Settings, fake_render: FakeRender, monkeypatch: pytest.MonkeyPatch
) -> None:
    engine = _engine(tmp_settings, scenarios.happy_replies(), pitch="qwen3:8b")
    try:
        app_id, run_id = deliver_new(engine)
        real = models.base_url_of
        monkeypatch.setattr(
            models,
            "base_url_of",
            lambda m: (
                "http://127.0.0.1:11434/v1" if models.model_id_of(m) == "qwen3:8b" else real(m)
            ),
        )
        status = _draw(engine, app_id)
        assert status["state"] == "ready", status
        rows = [c for c in engine.record.model_calls(run_id) if c["stage"] == "pitch"]
        assert [(r["cost_usd"], r["cost_status"]) for r in rows] == [(0.0, "local")] * 2
    finally:
        engine.close()


# --- 5. a reserved row before the provider ---


def test_5_a_crash_after_the_provider_leaves_a_reserved_row(
    tmp_settings: Settings, fake_render: FakeRender, monkeypatch: pytest.MonkeyPatch
) -> None:
    engine = _engine(tmp_settings, scenarios.happy_replies(), pitch=scenarios.PRICED_MODEL_ID)
    try:
        app_id, run_id = deliver_new(engine)
        real = Record._book

        def book(self: Record, *args: Any, **kwargs: Any) -> int:
            call = args[4]
            if args[1] == pitch.STAGE and call.outcome != "pending":
                raise RuntimeError("killed after the provider answered")
            return real(self, *args, **kwargs)

        monkeypatch.setattr(Record, "_book", book)
        status = _draw(engine, app_id)
        assert (status["state"], status["reason"]) == ("failed", pitch.METER_FAILED)
        rows = [c for c in engine.record.model_calls(run_id) if c["stage"] == "pitch"]
        assert [(r["outcome"], r["cost_usd"]) for r in rows] == [("pending", None)]
    finally:
        engine.close()


# --- 6. the time cap right before the commit ---


def test_6_a_revise_that_runs_out_the_clock_commits_nothing(
    tmp_settings: Settings, fake_render: FakeRender, monkeypatch: pytest.MonkeyPatch
) -> None:
    calls = [0]

    def reply() -> AIMessage:
        calls[0] += 1
        if calls[0] > 1:
            time.sleep(1.5)  # the revise: past the job's deadline
        return structured(PitchReply, GOOD)

    replies = scenarios.happy_replies()
    replies["pitch"] = reply
    engine = _engine(tmp_settings, replies)
    try:
        app_id, _ = deliver_new(engine)
        ws = workspace(engine, app_id)
        head = _head(ws)
        monkeypatch.setattr(pitch, "PITCH_SECONDS", 1.0)
        status = _draw(engine, app_id)
        assert (status["state"], status["reason"]) == ("failed", pitch.CAP_TIME)
        assert _head(ws) == head
    finally:
        engine.close()


# --- 7. a pitch killed while writing, or after its commit ---


def _dead_drawing(record: Record, app_id: str) -> None:
    record.append_event(
        "apps",
        "pitch",
        None,
        {"app_id": app_id, "state": "drawing", "owner": {"pid": 2**22 + 7, "start": 1}},
    )


def test_7_engine_start_puts_back_what_a_killed_pitch_wrote_only(
    tmp_settings: Settings, monkeypatch: pytest.MonkeyPatch
) -> None:
    h = harness(tmp_settings)
    app_id, _ = deliver_new(h.engine)
    ws = workspace(h.engine, app_id)
    job = h.engine.settings.data_dir / "pitch" / app_id / "job-1"
    _half_written(ws, app_id, job, monkeypatch)
    assert git(ws, "status", "--porcelain") != ""
    _dead_drawing(h.engine.record, app_id)
    h.engine.close()
    again = Engine(tmp_settings, models=ScriptedModels(scenarios.happy_replies()))
    try:
        assert git(ws, "status", "--porcelain") == ""
        status = pitch.pitch_status(again, app_id)
        assert (status["state"], status["reason"]) == ("failed", pitch.STOPPED)
    finally:
        again.close()
    # with a change of the person's beside it: only the engine's file goes
    _half_written(ws, app_id, job, monkeypatch)
    (ws / "index.html").write_text("<p>mine</p>\n", encoding="utf-8")
    third = Engine(tmp_settings, models=ScriptedModels(scenarios.happy_replies()))
    _dead_drawing(third.record, app_id)
    third.close()
    fourth = Engine(tmp_settings, models=ScriptedModels(scenarios.happy_replies()))
    try:
        assert git(ws, "status", "--porcelain") == "M index.html"
    finally:
        fourth.close()


def _half_written(ws: Path, app_id: str, job: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """`commit_files` killed after moving its first file in (nothing put back)."""
    moved: list[str] = []
    real = pitch._move_in

    def move(root: Path, rel: str, src: Path) -> None:
        if moved:
            raise KeyboardInterrupt
        moved.append(rel)
        real(root, rel, src)

    with monkeypatch.context() as m:
        m.setattr(pitch, "_move_in", move)
        m.setattr(pitch, "_restore_listed", lambda *a, **k: None)
        with pytest.raises(KeyboardInterrupt):
            pitch.commit_files(ws, app_id, _head(ws), _files(), job_dir=job)


def test_7_a_failure_after_the_commit_still_reports_ready(
    h: Harness, fake_render: FakeRender, monkeypatch: pytest.MonkeyPatch
) -> None:
    app_id, _ = deliver_new(h.engine)

    def broken(*_: Any) -> None:
        raise OSError("disk full")

    monkeypatch.setattr(pitch, "_tidy", broken)
    status = _draw(h.engine, app_id)
    assert status["state"] == "ready"
    assert status["commit"] == _head(workspace(h.engine, app_id))


# --- 8. a hung renderer and its browser ---

HUNG = """
import json, os, subprocess, sys, time
folder = sys.argv[1]
child = subprocess.Popen(["bash", "-c", "exec -a headless_shell sleep 300"], start_new_session=True)
time.sleep(0.3)
stat = open(f"/proc/{child.pid}/stat").read()
start = int(stat[stat.rfind(")") + 2 :].split()[19])
with open(os.path.join(folder, "browser.json"), "w") as f:
    json.dump({"procs": [{"pid": child.pid, "start": start}],
               "pgids": [{"pgid": child.pid, "start": start}]}, f)
time.sleep(300)
"""


def test_8_a_hung_renderer_and_its_browser_group_are_killed(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(
        pitch, "_render_cmd", lambda folder, limit: [sys.executable, "-c", HUNG, str(folder)]
    )
    monkeypatch.setattr(pitch, "RENDER_SECONDS", 2.0)
    folder = tmp_path / "r"
    with pytest.raises(pitch._Failed):
        pitch.render_pages(folder, [SCRIPTED_PAGE1, SCRIPTED_PAGE2], 60.0)
    pid = json.loads((folder / "browser.json").read_text())["procs"][0]["pid"]
    deadline = time.monotonic() + 5
    while time.monotonic() < deadline and _alive(pid):
        time.sleep(0.05)
    assert not _alive(pid)


def _alive(pid: int) -> bool:
    try:
        state = Path(f"/proc/{pid}/stat").read_text().rsplit(")", 1)[1].split()[0]
    except (OSError, IndexError):
        return False
    return state not in ("Z", "X")


@pytest.mark.browser
def test_8_the_renderer_kills_its_own_browser_at_its_limit(tmp_path: Path) -> None:
    folder = tmp_path / "r"
    folder.mkdir()
    (folder / "page1.svg").write_text(pitch_svg.clean_svg(SCRIPTED_PAGE1), encoding="utf-8")
    (folder / "page2.svg").write_text(pitch_svg.clean_svg(SCRIPTED_PAGE2), encoding="utf-8")
    env = {**os.environ, "FACTORY_TEST_PITCH_HANG": "1"}
    started = time.monotonic()
    out = subprocess.run(
        [sys.executable, "-P", "-m", "app_factory.pitch_render", "--limit", "8", str(folder),
         "page1.svg", "page2.svg"],
        env=env, capture_output=True, text=True, timeout=60, check=False,
    )  # fmt: skip
    assert out.returncode != 0 and time.monotonic() - started < 30
    pids = [p["pid"] for p in json.loads((folder / "browser.json").read_text())["procs"]]
    assert pids
    time.sleep(0.5)
    assert not any(_alive(p) for p in pids)


# --- 9. two engines, one app ---


def test_9_start_waits_for_the_apps_file_lock(h: Harness, fake_render: FakeRender) -> None:
    app_id, _ = deliver_new(h.engine)
    lock = h.engine.settings.data_dir / "pitch" / f"{app_id}.lock"
    lock.parent.mkdir(parents=True, exist_ok=True)
    holder = lock.open("ab")
    fcntl.flock(holder, fcntl.LOCK_EX)
    done = threading.Event()

    def start() -> None:
        pitch.PitchService(h.engine).start(app_id)
        done.set()

    t = threading.Thread(target=start)
    t.start()
    try:
        assert not done.wait(0.5)  # another engine holds the lock
    finally:
        fcntl.flock(holder, fcntl.LOCK_UN)
        holder.close()
    assert done.wait(10)
    t.join()
    join(h.engine)
    assert pitch.pitch_status(h.engine, app_id)["state"] == "ready"


def test_9_each_job_renders_in_its_own_folder(h: Harness, monkeypatch: pytest.MonkeyPatch) -> None:
    folders: list[Path] = []

    def fake(folder: Path, pages: list[str], seconds: float) -> pitch.Rendered:
        folders.append(folder)
        return FakeRender()(folder, pages, seconds)

    monkeypatch.setattr(pitch, "render_pages", fake)
    app_id, _ = deliver_new(h.engine)
    _draw(h.engine, app_id)
    _draw(h.engine, app_id)
    assert len(folders) == 4 and len(set(folders)) == 4
    assert all(app_id in str(f) for f in folders)
