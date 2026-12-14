"""T1: the target is proposed and offered (ADR-019 sections 2.1, 4.3). `target_of` reads
"flutter", "Android" or "phone app" as whole words in any case; shape writes `spec.target`
from the idea; a follow-up's `intake` sets `state.target` from the app's record and shape
keeps it; the payload has `target` and `targets`; a kit reporting missing items gives
`available: false` with those lines; `ready` runs once per approval interrupt; on
`flutter-android` `native` is unavailable with its `why` and the outside builders are
available when found; the layouts stage is skipped for a phone app."""

from pathlib import Path

import pytest

from app_factory import nodes, outside_builder
from app_factory.plugs import ScriptedFlutterKit
from outside_fakes import (
    PHONE_IDEA,
    oc_phone_success,
    phone_approve,
    phone_engine,
    settings_for,
    stand_in,
)


@pytest.mark.parametrize(
    "text",
    [
        "A Flutter app",
        "an ANDROID tool",
        "a phone app for gym sets",
        "Phone App: water",
        "build it in flutter.",
        "(android)",
        "a phone  app",
    ],
)
def test_target_of_reads_a_phone_app(text: str) -> None:
    assert nodes.target_of(text) == "flutter-android"


@pytest.mark.parametrize(
    "text",
    [
        "A web page",
        "androids dream",
        "a smartphone application",
        "fluttering leaves",
        "a phone application",
        "a telephone app",
        "phone apps",
        "",
    ],
)
def test_target_of_reads_a_web_page_otherwise(text: str) -> None:
    assert nodes.target_of(text) == "web-small"


def _phone(tmp_path: Path, kit: ScriptedFlutterKit | None = None, plan=None):
    fake = stand_in(tmp_path / "bin", plan or [oc_phone_success()])
    settings = settings_for(tmp_path, fake.program, builder="opencode")
    return phone_engine(settings, kit=kit), fake


def test_a_phone_idea_is_shaped_and_offered_as_a_phone_app(tmp_path: Path) -> None:
    kit = ScriptedFlutterKit()
    engine, _ = _phone(tmp_path, kit)
    try:
        run_id = engine.start(PHONE_IDEA)
        view = engine.view(run_id)
        assert view.waiting_for == "spec"
        payload = view.pending or {}
        assert payload["spec"]["target"] == "flutter-android"
        assert payload["target"] == "flutter-android"
        assert payload["targets"] == [
            {
                "name": "web-small",
                "label": "Small web page",
                "available": True,
                "missing": [],
                "warning": None,
            },
            {
                "name": "flutter-android",
                "label": "Android phone app (Flutter)",
                "available": True,
                "missing": [],
                "warning": nodes.FLUTTER_WARNING,
            },
        ]
        assert nodes.FLUTTER_WARNING == (
            "A phone app is built by an outside builder and checked on the Android emulator."
            " Every check is a build, so a run takes up to 90 minutes."
        )
        builders = {b["name"]: b for b in payload["builders"]}
        assert builders["native"]["available"] is False
        assert builders["native"]["why"] == "The built-in builder builds web pages only."
        assert builders["opencode"]["available"] is True
        assert builders["claude-code"]["available"] is True
        assert payload["builder_default"] == "opencode"
        # layouts skipped: no row, no call, none offered
        assert payload["layouts"] == []
        assert "layouts" not in [s.stage for s in engine.record.stages(run_id)]
        assert engine.models.calls_for("layouts") == []  # type: ignore[attr-defined]
        # ready ran once for this interrupt; reading the payload again does not run it
        assert kit.ready_calls == 1
        engine.view(run_id)
        engine.view(run_id)
        assert kit.ready_calls == 1
        engine.answer(run_id, "spec", phone_approve(), "t")
        # the node ran again on the answer: the cached result, no second check; the
        # stages that start with one (tests, each checks) add theirs
        starts = [
            s for s in engine.record.stages(run_id) if s.stage in ("criteria_tests", "checks")
        ]
        assert starts and kit.ready_calls == 1 + len(starts)
    finally:
        engine.close()


def test_a_kit_with_missing_items_makes_the_phone_target_unavailable(tmp_path: Path) -> None:
    missing = ["bubblewrap (bwrap) is not installed or not allowed", "run factory flutter setup"]
    engine, _ = _phone(tmp_path, ScriptedFlutterKit(missing=list(missing)))
    try:
        run_id = engine.start(PHONE_IDEA)
        payload = engine.view(run_id).pending or {}
        phone = payload["targets"][1]
        assert phone["available"] is False and phone["missing"] == missing
        assert phone["warning"] == nodes.FLUTTER_WARNING
        assert payload["targets"][0]["available"] is True
    finally:
        engine.close()


def test_a_web_idea_offers_both_targets_with_the_web_one_shaped(tmp_path: Path) -> None:
    kit = ScriptedFlutterKit()
    engine, _ = _phone(tmp_path, kit)
    try:
        run_id = engine.start("a shopping list page")
        payload = engine.view(run_id).pending or {}
        assert payload["spec"]["target"] == "web-small"
        assert payload["target"] == "web-small"
        assert [t["name"] for t in payload["targets"]] == ["web-small", "flutter-android"]
        builders = {b["name"]: b for b in payload["builders"]}
        assert builders["native"]["available"] is True and "why" not in builders["native"]
        assert builders["opencode"]["available"] is True
    finally:
        engine.close()


def test_outside_builders_not_found_are_unavailable_on_a_phone_app(tmp_path: Path) -> None:
    settings = settings_for(tmp_path, None)
    settings = settings.__class__(
        **{**settings.__dict__, "opencode_bin": "/nowhere/opencode", "claude_code_bin": "/no/c"}
    )
    offered = outside_builder.choices(settings, "flutter-android")
    assert [(b["name"], b["available"]) for b in offered] == [
        ("native", False),
        ("opencode", False),
        ("claude-code", False),
    ]


def test_a_follow_up_takes_its_target_from_the_app_record(tmp_path: Path) -> None:
    engine, _ = _phone(tmp_path)
    try:
        run_id = engine.start(PHONE_IDEA)
        view = engine.answer(run_id, "spec", phone_approve(), "t")
        assert view.waiting_for == "result"
        assert engine.answer(run_id, "result", {"decision": "accept"}, "t").summary.status == (
            "delivered"
        )
        app_id = engine.record.app_of(run_id)
        assert app_id is not None
        # the request names no phone at all: the app keeps its target
        follow = engine.start_follow_up(app_id, "add a clear button", "feature")
        values = engine.state(follow).values
        assert values["target"] == "flutter-android"
        assert values["spec"]["target"] == "flutter-android"
        assert (engine.view(follow).pending or {})["target"] == "flutter-android"
    finally:
        engine.close()


def test_intake_of_a_new_run_sets_no_target(tmp_path: Path) -> None:
    engine, _ = _phone(tmp_path)
    try:
        run_id = engine.start(PHONE_IDEA)
        assert "target" not in engine.state(run_id).values
    finally:
        engine.close()
