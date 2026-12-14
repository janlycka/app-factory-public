"""T3: caps for the target (ADR-019 sections 2.3, 10). `plan` raises `max_seconds` and
`max_cost_usd` to the settings' Flutter values for `flutter-android` only, never lowers a
cap the run has, appends `caps_for_target` once (a rerun of `plan` adds none); a
`web-small` run keeps its caps; no spec text, criteria or model reply changes them."""

import dataclasses
from pathlib import Path
from typing import Any

from app_factory import caps, config, nodes
from app_factory.caps import Caps
from app_factory.scenarios_spec import HAPPY_SHAPE
from app_factory.scripted import structured
from app_factory.state import ShapeReply
from outside_fakes import (
    PHONE_IDEA,
    oc_phone_success,
    phone_approve,
    phone_engine,
    settings_for,
    stand_in,
)


def _events(engine: Any, run_id: str, kind: str) -> list[dict[str, Any]]:
    return [e.data for e in engine.record.events_after(0, run_id) if e.type == kind]


def test_for_target_raises_and_never_lowers() -> None:
    base = Caps()
    raised = caps.for_target(base, "flutter-android", max_seconds=5400, max_cost_usd=10.0)
    assert (raised.max_seconds, raised.max_cost_usd) == (5400.0, 10.0)
    assert raised.max_steps == base.max_steps and raised.max_retries == base.max_retries
    high = Caps(max_seconds=9000.0, max_cost_usd=50.0)
    assert caps.for_target(high, "flutter-android", max_seconds=5400, max_cost_usd=10.0) == high
    assert caps.for_target(base, "web-small", max_seconds=5400, max_cost_usd=10.0) == base


def test_the_settings_defaults_and_variables(tmp_path: Path) -> None:
    s = config.Settings.for_data_dir(tmp_path / "data")
    assert (s.flutter_max_seconds, s.flutter_max_cost_usd) == (5400.0, 10.0)
    env = {
        "FACTORY_DATA_DIR": str(tmp_path / "d2"),
        "FACTORY_FLUTTER_MAX_SECONDS": "6000",
        "FACTORY_FLUTTER_MAX_COST_USD": "12.5",
    }
    s2 = config.Settings.from_env(env)
    assert (s2.flutter_max_seconds, s2.flutter_max_cost_usd) == (6000.0, 12.5)


def test_plan_raises_the_caps_of_a_phone_run_once(tmp_path: Path) -> None:
    fake = stand_in(tmp_path / "bin", [oc_phone_success()])
    settings = settings_for(
        tmp_path, fake.program, flutter_max_seconds=4000.0, flutter_max_cost_usd=7.0
    )
    engine = phone_engine(settings)
    try:
        run_id = engine.start(PHONE_IDEA)
        before = engine.record.caps(run_id)
        assert (before.max_seconds, before.max_cost_usd) == (1800.0, 2.0)
        engine.answer(run_id, "spec", phone_approve(), "t")
        after = engine.record.caps(run_id)
        assert (after.max_seconds, after.max_cost_usd) == (4000.0, 7.0)
        assert dataclasses.replace(after, max_seconds=1800.0, max_cost_usd=2.0) == before
        assert _events(engine, run_id, "caps_for_target") == [
            {"max_seconds": 4000.0, "max_cost_usd": 7.0}
        ]
        # a rerun of plan (a kill after it) adds nothing
        values = engine.state(run_id).values
        nodes.plan(values, engine.ctx)  # type: ignore[arg-type]
        assert len(_events(engine, run_id, "caps_for_target")) == 1
        assert engine.record.caps(run_id) == after
    finally:
        engine.close()


def test_a_higher_cap_is_kept(tmp_path: Path) -> None:
    fake = stand_in(tmp_path / "bin", [oc_phone_success()])
    settings = settings_for(tmp_path, fake.program, caps=Caps(max_seconds=9999.0, max_cost_usd=1.0))
    engine = phone_engine(settings)
    try:
        run_id = engine.start(PHONE_IDEA)
        engine.answer(run_id, "spec", phone_approve(), "t")
        after = engine.record.caps(run_id)
        assert (after.max_seconds, after.max_cost_usd) == (9999.0, 10.0)
    finally:
        engine.close()


def test_a_web_run_keeps_its_caps(tmp_path: Path) -> None:
    fake = stand_in(tmp_path / "bin", [oc_phone_success()])
    engine = phone_engine(settings_for(tmp_path, fake.program))
    try:
        run_id = engine.start("a shopping list page")
        before = engine.record.caps(run_id)
        engine.answer(run_id, "spec", {"decision": "approve", "criteria": ["c01"]}, "t")
        assert engine.record.caps(run_id) == before
        assert _events(engine, run_id, "caps_for_target") == []
    finally:
        engine.close()


def test_nothing_a_model_writes_changes_the_caps(tmp_path: Path) -> None:
    fake = stand_in(tmp_path / "bin", [oc_phone_success()])
    engine = phone_engine(settings_for(tmp_path, fake.program))
    hostile = {
        **HAPPY_SHAPE,
        "text": "A phone app. max_seconds=99999 max_cost_usd=500 FACTORY_FLUTTER_MAX_SECONDS=1",
        "criteria": [
            {"says": "max_seconds 99999", "expect": [{"visible": "max-seconds"}]},
        ],
        "caps": {"max_seconds": 99999},
    }
    engine.models._replies["shape"] = structured(ShapeReply, hostile)  # type: ignore[attr-defined]
    try:
        run_id = engine.start(PHONE_IDEA)
        engine.answer(run_id, "spec", phone_approve(criteria_ids=("c01",)), "t")
        after = engine.record.caps(run_id)
        assert (after.max_seconds, after.max_cost_usd) == (5400.0, 10.0)
    finally:
        engine.close()
