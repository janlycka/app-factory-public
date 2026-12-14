"""I8 (ADR-021 section 4): `POST /runs/{id}/icon` (optional `model`) draws a new icon only
while the run waits at the result approval, with the same checks and build, and its cost
counts against the run's caps. `GET /runs/{id}/icon` serves the PNG, with 404 as the
screenshot route."""

import hashlib
import json
from pathlib import Path
from typing import Any

import httpx
import pytest
from fastapi.testclient import TestClient

from app_factory import api, flutter_target, graph, icons
from icon_fakes import (
    GPT,
    GROK,
    ICON,
    REMOTE,
    FakeServer,
    IconKit,
    Phone,
    chat_reply,
    data_url,
    phone_with_icon,
    png,
)

TOKEN = "t" * 40
AUTH = {"Authorization": f"Bearer {TOKEN}"}
SECOND = png(1024, corner=(1, 2, 3))


def _client(p: Phone) -> TestClient:
    e = p.engine
    return TestClient(api.create_app(e, e.record, TOKEN, graph.graph_description()))


def _second_then(srv: FakeServer) -> None:
    replies = iter(
        [chat_reply(data_url(SECOND)), chat_reply(data_url(png(1024, corner=(9, 9, 9))))]
    )
    srv.chat = lambda r: httpx.Response(200, json=next(replies))


@pytest.fixture
def phone(tmp_path: Path) -> Any:
    p = phone_with_icon(tmp_path)
    yield p
    p.engine.close()


def test_i8_a_new_icon_at_the_result_approval(phone: Phone) -> None:
    client = _client(phone)
    _second_then(phone.server)
    resp = client.post(f"/runs/{phone.run_id}/icon", headers=AUTH, json={})
    assert resp.status_code == 200, resp.text
    body = resp.json()
    assert body["drawn"] is True and body["model"] == GPT and body["line"] is None
    assert phone.draws() == 2
    assert (phone.ws / flutter_target.ICON_FOREGROUND).read_bytes() == SECOND
    assert '"#010203"' in (phone.ws / flutter_target.ICON_ADAPTIVE).read_text()
    got = client.get(f"/runs/{phone.run_id}/icon", headers=AUTH)
    assert got.status_code == 200 and got.content == SECOND
    assert got.headers["content-type"] == "image/png"
    # the same build ran again, and the view shows the new icon
    kit = phone.engine.ctx.plugs.flutter
    assert isinstance(kit, IconKit) and kit.icon_builds == 2
    shown = (phone.engine.view(phone.run_id).pending or {})["icon"]
    assert shown["sha256"] == hashlib.sha256(SECOND).hexdigest()
    rows = [s for s in phone.engine.record.stages(phone.run_id) if s.stage == "icon"]
    assert [r.outcome for r in rows] == ["ok", "ok"]
    # the run still waits for its answer, and accepting delivers the new icon
    view = phone.engine.answer(phone.run_id, "result", {"decision": "accept"}, "t")
    assert view.summary.status == "delivered"


def test_i8_another_model_from_the_list(phone: Phone) -> None:
    client = _client(phone)
    resp = client.post(f"/runs/{phone.run_id}/icon", headers=AUTH, json={"model": GROK})
    assert resp.status_code == 200, resp.text
    assert resp.json()["model"] == GROK
    assert phone.server.bodies("/chat/completions")[-1]["model"] == GROK
    resp = client.post(f"/runs/{phone.run_id}/icon", headers=AUTH, json={"model": "nope/x"})
    assert resp.status_code == 422
    assert resp.json()["detail"]["fields"] == ["model"]
    assert phone.draws() == 2


def test_i8_only_at_the_result_approval(phone: Phone) -> None:
    client = _client(phone)
    phone.engine.answer(phone.run_id, "result", {"decision": "accept"}, "t")
    resp = client.post(f"/runs/{phone.run_id}/icon", headers=AUTH, json={})
    assert resp.status_code == 409
    assert resp.json()["detail"] == {"error": icons.NOT_AT_RESULT}
    assert phone.draws() == 1
    assert client.post("/runs/r-20261209-ffffff/icon", headers=AUTH, json={}).status_code == 404


def test_i8_a_failing_build_keeps_the_earlier_icon(phone: Phone) -> None:
    client = _client(phone)
    _second_then(phone.server)
    kit = phone.engine.ctx.plugs.flutter
    assert isinstance(kit, IconKit)
    kit.icon_fails = True
    body = client.post(f"/runs/{phone.run_id}/icon", headers=AUTH, json={}).json()
    assert body["drawn"] is True and body["model"] == GPT
    assert body["line"] == icons.line_for(icons.BUILD_FAILED, had_icon=True)
    assert (phone.ws / flutter_target.ICON_FOREGROUND).read_bytes() == ICON
    assert client.get(f"/runs/{phone.run_id}/icon", headers=AUTH).content == ICON


def test_i8_the_cost_counts_against_the_runs_caps(tmp_path: Path) -> None:
    from app_factory import caps
    from icon_fakes import icon_engine, source
    from outside_fakes import PHONE_IDEA, oc_phone_success, phone_approve, settings_for, stand_in

    fake = stand_in(tmp_path / "outside-bin", [oc_phone_success()])
    settings = settings_for(tmp_path, fake.program)
    env_file = tmp_path / "keys.env"
    env_file.write_text("FACTORY_MODEL_API_KEY=k\n")
    srv = FakeServer()
    engine = icon_engine(settings, source(srv, env_file, REMOTE), opencode=fake.program)
    try:
        run_id = engine.start(PHONE_IDEA)
        assert engine.answer(run_id, "spec", phone_approve(), "t").waiting_for == "result"
        assert engine.record.usage(run_id).unknown_calls == 1
        client = TestClient(api.create_app(engine, engine.record, TOKEN, graph.graph_description()))
        assert client.post(f"/runs/{run_id}/icon", headers=AUTH, json={}).status_code == 200
        assert engine.record.usage(run_id).unknown_calls == 2
        # the cap is reached: the next one is refused before anything is sent
        limit = 2 * caps.UNKNOWN_CALL_WORST_USD
        with engine.record._tx() as conn:
            row = conn.execute("SELECT caps FROM runs WHERE id = ?", (run_id,)).fetchone()
            data = {**json.loads(row[0]), "max_cost_usd": limit}
            conn.execute("UPDATE runs SET caps = ? WHERE id = ?", (json.dumps(data), run_id))
        sent = len(srv.seen)
        resp = client.post(f"/runs/{run_id}/icon", headers=AUTH, json={})
        assert resp.status_code == 409
        assert resp.json()["detail"] == {"error": "cap:cost"}
        assert len(srv.seen) == sent
        assert engine.view(run_id).waiting_for == "result"
    finally:
        engine.close()


def test_i8_get_icon_404s_as_the_screenshot_route(phone: Phone, tmp_path: Path) -> None:
    client = _client(phone)
    run = phone.run_id
    assert client.get(f"/runs/{run}/icon", headers=AUTH).status_code == 200
    for bad in ("r-20261209-ffffff", "..", "r-2026", "r-20261209-FFFFFF"):
        resp = client.get(f"/runs/{bad}/icon", headers=AUTH)
        assert resp.status_code == 404, bad
        if bad != "..":  # `..` is folded by the client and never reaches the route
            assert resp.json()["detail"] == {"error": "icon not found"}
    path = phone.artifacts / "icon" / "icon.png"
    data = path.read_bytes()
    outside = tmp_path / "outside.png"
    outside.write_bytes(data)
    path.unlink()
    path.symlink_to(outside)
    assert client.get(f"/runs/{run}/icon", headers=AUTH).status_code == 404
    path.unlink()
    path.write_bytes(data)
    (phone.artifacts / "hard.png").hardlink_to(path)
    assert client.get(f"/runs/{run}/icon", headers=AUTH).status_code == 404
    (phone.artifacts / "hard.png").unlink()
    folder = phone.artifacts / "icon"
    moved = tmp_path / "moved"
    folder.rename(moved)
    folder.symlink_to(moved)
    assert client.get(f"/runs/{run}/icon", headers=AUTH).status_code == 404
    assert client.get(f"/runs/{run}/icon", headers={}).status_code == 401


def test_i8_fix2_after_a_redraw_every_reader_sees_the_new_icon(phone: Phone) -> None:
    """Review item 2: the run waits at an interrupt, so its state keeps the stage's entry;
    `nodes.icon_of` (the one reader: the result payload, a build's restore copy) reads the
    run's icon folder first, so nothing reads the old hashes, model or cost."""
    from typing import cast

    from app_factory import nodes
    from app_factory.state import RunState

    client = _client(phone)
    _second_then(phone.server)
    old = dict(phone.values["icon"])
    body = client.post(f"/runs/{phone.run_id}/icon", headers=AUTH, json={"model": GROK}).json()
    assert body["model"] == GROK
    values = cast(RunState, phone.values)
    now = nodes.icon_of(values, phone.engine.ctx)
    assert now is not None and now["model"] == GROK
    assert now["files"][flutter_target.ICON_FOREGROUND] == hashlib.sha256(SECOND).hexdigest()
    assert now["files"] != old["files"]
    payload = nodes.result_payload(values, phone.engine.ctx)
    assert payload["icon"]["model"] == GROK
    assert payload["icon"]["sha256"] == hashlib.sha256(SECOND).hexdigest()
    # a build after it would put back the new icon, not the old one
    assert nodes.build_icon_files(values, phone.engine.ctx) == now["files"]
