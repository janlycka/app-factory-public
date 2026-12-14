"""W6: the scripted flow end to end (ADR-019 sections 7.2, 8.3, 11). The `flutter`
scenario with `ScriptedFlutterKit` and a stand-in outside builder that writes
`lib/main.dart` with `// passes:` markers goes intake, shape, approval, plan, tests, build,
checks, review to the result approval; the probe and checks go to the kit, never to the web
checker; the result payload has the fixed items, the criterion items and a screenshot path;
the reviewer got the screenshot as an image, the phone note and `pubspec.yaml` plus
`lib/**/*.dart` only; `builder: web-small only` no longer stops an outside builder, and
`native` on a phone spec is refused at the approval and, in an old checkpoint that reaches
`build`, stops the run."""

from pathlib import Path
from typing import Any

import pytest

from app_factory import check_names, nodes, outside_builder, prompts
from app_factory.errors import InvalidAnswerError
from app_factory.plugs import CheckRequest, ScriptedFlutterKit
from outside_fakes import (
    PHONE_IDEA,
    oc_phone_success,
    phone_approve,
    phone_engine,
    settings_for,
    stand_in,
)


class _NoWebChecker:
    """Fails the test if anything asks the web checker."""

    def check(self, req: CheckRequest) -> dict[str, Any]:
        raise AssertionError("the web checker was asked on a phone app")


def _text_of(message: Any) -> str:
    content = message.content
    if isinstance(content, str):
        return content
    return "\n".join(p.get("text", "") for p in content if isinstance(p, dict))


def test_a_phone_app_goes_end_to_end(tmp_path: Path) -> None:
    kit = ScriptedFlutterKit()
    fake = stand_in(tmp_path / "bin", [oc_phone_success()])
    engine = phone_engine(settings_for(tmp_path, fake.program), kit=kit, checker=_NoWebChecker())
    try:
        run_id = engine.start(PHONE_IDEA)
        view = engine.answer(run_id, "spec", phone_approve(), "t")
        assert view.waiting_for == "result", view.summary.stop_reason
        stages = [s.stage for s in engine.record.stages(run_id)]
        order = [
            "intake",
            "shape",
            "approve_spec",
            "plan",
            "criteria_tests",
            "build",
            "checks",
            "review",
        ]
        assert [s for s in stages if s in order] == order
        assert fake.count == 1
        build = engine.state(run_id).values["builds"][-1]
        assert build["status"] == "done"
        # probe and checks went to the kit
        checks = [c for c in kit.calls if c[0] == "check"]
        assert [c[1] for c in checks] == [check_names.PROBE, None]
        payload = view.pending or {}
        items = [i["name"] for i in payload["checks"]["items"]]
        assert items == [
            "pub-get",
            "flutter-analyze",
            "criterion:c01",
            "criterion:c02",
            "criterion:c03",
            "flutter-test",
            "flutter-build-debug",
            "emulator-run",
        ]
        assert payload["checks"]["passed"] is True
        shot = payload["checks"]["screenshot"]
        assert shot == f"artifacts/{run_id}/screenshot-r0.png"
        assert (engine.settings.data_dir / shot).read_bytes().startswith(b"\x89PNG\r\n\x1a\n")
        # the reviewer saw the screenshot, the phone note and the app's own files only
        (call,) = engine.models.calls_for("reviewer:r0")  # type: ignore[attr-defined]
        human = call.messages[-1]
        assert isinstance(human.content, list)
        assert any(p.get("type") == "image_url" for p in human.content)
        text = _text_of(human)
        assert prompts.REVIEW_PHONE_IMAGE in text
        assert prompts.REVIEW_PHONE_IMAGE == (
            "The attached image is the app's first screen on an Android phone emulator."
        )
        assert "The attached image is the page." not in text
        assert "== pubspec.yaml ==" in text and "== lib/main.dart ==" in text
        for other in (
            "analysis_options.yaml",
            "factory_criteria_test.dart",
            "android/",
            ".gitignore",
        ):
            assert f"== {other}" not in text
        review = engine.state(run_id).values["reviews"][-1]
        assert review["image"] is True
        done = engine.answer(run_id, "result", {"decision": "accept"}, "t")
        assert done.summary.status == "delivered"
    finally:
        engine.close()


def test_native_on_a_phone_spec_is_refused_at_the_approval(tmp_path: Path) -> None:
    fake = stand_in(tmp_path / "bin", [oc_phone_success()])
    engine = phone_engine(settings_for(tmp_path, fake.program))
    try:
        run_id = engine.start(PHONE_IDEA)
        with pytest.raises(InvalidAnswerError) as exc:
            engine.answer(
                run_id,
                "spec",
                {"decision": "approve", "criteria": ["c01"], "target": "flutter-android"},
                "t",
            )
        assert exc.value.fields == ["builder"]
    finally:
        engine.close()


def test_an_old_checkpoint_with_native_on_a_phone_spec_stops_in_build(tmp_path: Path) -> None:
    fake = stand_in(tmp_path / "bin", [oc_phone_success()])
    engine = phone_engine(settings_for(tmp_path, fake.program))
    try:
        run_id = engine.start(PHONE_IDEA)
        engine.answer(run_id, "spec", phone_approve(), "t")
        values = dict(engine.state(run_id).values)
        values["plan"] = {**values["plan"], "builder": "native"}
        cmd = nodes.run_stage("build", nodes.build, values, engine.ctx)  # type: ignore[arg-type]
        assert cmd.goto == "stopped"
        assert cmd.update == {"stop_reason": outside_builder.WEB_SMALL_ONLY}
        # an outside builder on the same plan is not stopped for its target
        values["plan"] = {**values["plan"], "builder": "opencode"}
        plug = nodes._builder_plug(values, engine.ctx, run_id)  # type: ignore[arg-type]
        assert isinstance(plug, outside_builder.OutsideBuilder)
    finally:
        engine.close()
