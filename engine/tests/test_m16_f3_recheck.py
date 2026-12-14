"""Review F3 (M16 task 4): completing the Flutter setup or installing an outside builder
unblocks a phone spec already waiting for approval. `Engine.recheck(run_id)` asks the
Flutter kit and the outside builders again for the pending spec approval and refreshes its
`targets`, `builders` and `builder_default` (the shaped spec, its target and everything
else in the payload kept); `view` shows the refreshed options and answer validation uses
the same ones. `POST /runs/{run_id}/recheck` (token, 127.0.0.1, as every route) does it
for the desktop."""

from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient

from app_factory import api, graph
from app_factory.errors import InvalidAnswerError, RunNotWaitingError
from app_factory.plugs import ScriptedFlutterKit
from fakes_api import AUTH, TOKEN
from outside_fakes import (
    PHONE_IDEA,
    oc_phone_success,
    phone_approve,
    phone_engine,
    settings_for,
    stand_in,
)

MISSING = ["run factory flutter setup"]


def _phone(payload: dict[str, Any]) -> dict[str, Any]:
    return next(t for t in payload["targets"] if t["name"] == "flutter-android")


def _builders(payload: dict[str, Any]) -> dict[str, bool]:
    return {b["name"]: b["available"] for b in payload["builders"]}


def _engine(tmp_path: Path, kit: ScriptedFlutterKit):
    fake = stand_in(tmp_path / "bin", [oc_phone_success()])
    return phone_engine(settings_for(tmp_path, fake.program), kit=kit)


def test_a_recheck_after_the_setup_unblocks_the_waiting_phone_spec(tmp_path: Path) -> None:
    kit = ScriptedFlutterKit(missing=list(MISSING))
    engine = _engine(tmp_path, kit)
    try:
        run_id = engine.start(PHONE_IDEA)
        before = engine.view(run_id).pending or {}
        assert _phone(before)["available"] is False
        with pytest.raises(InvalidAnswerError):
            engine.answer(run_id, "spec", phone_approve(), "t")
        kit.missing = []  # the person ran `factory flutter setup`
        # reading the view again does not repeat the check (ADR-019 section 2.1)
        assert _phone(engine.view(run_id).pending or {})["available"] is False
        after = engine.recheck(run_id).pending or {}
        assert _phone(after) == {**_phone(before), "available": True, "missing": []}
        # the shaped spec and everything else stay as they were
        assert {k: v for k, v in after.items() if k != "targets"} == {
            k: v for k, v in before.items() if k != "targets"
        }
        assert _phone(engine.view(run_id).pending or {})["available"] is True
        view = engine.answer(run_id, "spec", phone_approve(), "t")
        assert view.waiting_for == "result"
        assert engine.state(run_id).values["plan"]["target"] == "flutter-android"
    finally:
        engine.close()


def test_a_recheck_finds_an_outside_builder_installed_meanwhile(tmp_path: Path) -> None:
    program = tmp_path / "bin" / "opencode"
    engine = phone_engine(
        settings_for(tmp_path, program, builder="opencode"), kit=ScriptedFlutterKit()
    )
    try:
        run_id = engine.start(PHONE_IDEA)
        before = engine.view(run_id).pending or {}
        assert _builders(before) == {"native": False, "opencode": False, "claude-code": False}
        with pytest.raises(InvalidAnswerError) as exc:
            engine.answer(run_id, "spec", phone_approve(), "t")
        assert exc.value.fields == ["builder"]
        stand_in(tmp_path / "bin", [oc_phone_success()])  # installed now
        after = engine.recheck(run_id).pending or {}
        assert _builders(after) == {"native": False, "opencode": True, "claude-code": True}
        assert after["builder_default"] == "opencode"
        assert after["spec"] == before["spec"]
        assert engine.answer(run_id, "spec", phone_approve(), "t").waiting_for == "result"
    finally:
        engine.close()


def test_answer_validation_uses_the_refreshed_options(tmp_path: Path) -> None:
    """A recheck that finds the setup gone again refuses an approve the saved payload
    would have let through."""
    kit = ScriptedFlutterKit()
    engine = _engine(tmp_path, kit)
    try:
        run_id = engine.start(PHONE_IDEA)
        assert _phone(engine.view(run_id).pending or {})["available"] is True
        kit.missing = ["Android SDK not found"]
        after = engine.recheck(run_id).pending or {}
        assert _phone(after)["missing"] == ["Android SDK not found"]
        with pytest.raises(InvalidAnswerError) as exc:
            engine.answer(run_id, "spec", phone_approve(), "t")
        assert exc.value.fields == ["target"]
    finally:
        engine.close()


def test_a_recheck_after_an_engine_restart_unblocks_it(tmp_path: Path) -> None:
    fake = stand_in(tmp_path / "bin", [oc_phone_success()])
    settings = settings_for(tmp_path, fake.program)
    first = phone_engine(settings, kit=ScriptedFlutterKit(missing=list(MISSING)))
    try:
        run_id = first.start(PHONE_IDEA)
    finally:
        first.close()
    second = phone_engine(settings, kit=ScriptedFlutterKit())
    try:
        assert _phone(second.view(run_id).pending or {})["available"] is False
        assert _phone(second.recheck(run_id).pending or {})["available"] is True
        assert second.answer(run_id, "spec", phone_approve(), "t").waiting_for == "result"
    finally:
        second.close()


def test_a_recheck_of_a_run_not_waiting_for_a_spec_is_refused(tmp_path: Path) -> None:
    engine = _engine(tmp_path, ScriptedFlutterKit())
    try:
        run_id = engine.start(PHONE_IDEA)
        engine.answer(run_id, "spec", phone_approve(), "t")
        assert engine.view(run_id).waiting_for == "result"
        with pytest.raises(RunNotWaitingError):
            engine.recheck(run_id)
    finally:
        engine.close()


def test_the_recheck_route_needs_the_token_and_returns_the_view(tmp_path: Path) -> None:
    kit = ScriptedFlutterKit(missing=list(MISSING))
    engine = _engine(tmp_path, kit)
    try:
        run_id = engine.start(PHONE_IDEA)
        client = TestClient(api.create_app(engine, engine.record, TOKEN, graph.graph_description()))
        kit.missing = []
        assert client.post(f"/runs/{run_id}/recheck").status_code == 401
        assert _phone(engine.view(run_id).pending or {})["available"] is False
        resp = client.post(f"/runs/{run_id}/recheck", headers=AUTH)
        assert resp.status_code == 200
        assert _phone(resp.json()["pending"])["available"] is True
        assert client.post("/runs/r-20261207-000000/recheck", headers=AUTH).status_code == 404
    finally:
        engine.close()
