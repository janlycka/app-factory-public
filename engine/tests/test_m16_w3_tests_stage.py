"""W3: the tests stage (ADR-019 sections 6.1, 6.2, 6.4). The ready check runs first; a kit
reporting a missing item stops the run with `flutter: <first item>` (no retry, nothing
written); on a first run the kit's `prepare` makes the skeleton in the workspace; the stage
makes no model call; the file equals `generate(plan.criteria)`; `criteria_tests` in the
state holds path, sha256, text, ids and the protected files' texts and hashes; one
`criteria_tests_written` event; a copy in the artifacts folder."""

import hashlib
from pathlib import Path
from typing import Any

from app_factory import flutter_target
from app_factory.plugs import ScriptedFlutterKit
from outside_fakes import (
    PHONE_IDEA,
    oc_phone_success,
    phone_approve,
    phone_engine,
    settings_for,
    stand_in,
)


def _sha(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _events(engine: Any, run_id: str, kind: str) -> list[dict[str, Any]]:
    return [e.data for e in engine.record.events_after(0, run_id) if e.type == kind]


def test_the_stage_writes_the_generated_file(tmp_path: Path) -> None:
    kit = ScriptedFlutterKit()
    fake = stand_in(tmp_path / "bin", [oc_phone_success()])
    engine = phone_engine(settings_for(tmp_path, fake.program), kit=kit)
    try:
        run_id = engine.start(PHONE_IDEA)
        engine.answer(run_id, "spec", phone_approve(), "t")
        values = engine.state(run_id).values
        ws = Path(values["workspace"])
        crits = values["plan"]["criteria"]
        text = flutter_target.generate(crits)
        written = (ws / "test" / "factory_criteria_test.dart").read_bytes()
        assert written == text.encode("utf-8")
        ct = values["criteria_tests"]
        assert ct["path"] == "test/factory_criteria_test.dart"
        assert ct["sha256"] == _sha(written)
        assert ct["text"] == text
        assert ct["ids"] == ["c01", "c02", "c03"]
        protected = ct["protected"]
        assert sorted(protected) == sorted(flutter_target.PROTECTED)
        for rel, entry in protected.items():
            data = (ws / rel).read_bytes()
            assert entry["sha256"] == _sha(data)
            assert entry["text"].encode("utf-8") == data
        assert _events(engine, run_id, "criteria_tests_written") == [
            {"sha256": ct["sha256"], "tests": 3}
        ]
        copy = engine.settings.artifacts_dir / run_id / "factory_criteria_test.dart"
        assert copy.read_bytes() == written
        # the skeleton was made in the workspace, once, by the kit
        assert ("prepare", ws) in kit.calls
        assert (ws / "pubspec.yaml").is_file()
        assert (ws / "lib" / "main.dart").is_file()
        # no model call in the stage
        rows = [c for c in engine.record.model_calls(run_id) if c["stage"] == "criteria_tests"]
        assert rows == []
        tests_rows = [s for s in engine.record.stages(run_id) if s.stage == "criteria_tests"]
        assert [(s.outcome, s.cost_usd) for s in tests_rows] == [("ok", 0.0)]
        # the ready check ran first in the stage
        assert kit.calls[0] == ("ready",)  # the approval's
        assert kit.calls[1] == ("ready",)  # the stage's, before anything else
        assert kit.calls[2] == ("prepare", ws)
    finally:
        engine.close()


class _LateMissing(ScriptedFlutterKit):
    """Ready at the approval, missing at the tests stage."""

    def ready(self, settings: Any) -> list[str]:
        out = super().ready(settings)
        if self.ready_calls > 1:
            return ["Android emulator factory-test not found", "the emulator needs /dev/kvm"]
        return out


def test_a_kit_not_ready_stops_the_run_before_anything_is_written(tmp_path: Path) -> None:
    kit = _LateMissing()
    fake = stand_in(tmp_path / "bin", [oc_phone_success()])
    engine = phone_engine(settings_for(tmp_path, fake.program), kit=kit)
    try:
        run_id = engine.start(PHONE_IDEA)
        view = engine.answer(run_id, "spec", phone_approve(), "t")
        assert view.summary.status == "stopped"
        assert view.summary.stop_reason == "flutter: Android emulator factory-test not found"
        rows = [s for s in engine.record.stages(run_id) if s.stage == "criteria_tests"]
        assert [s.outcome for s in rows] == ["failed"]  # one row: never retried
        ws = Path(engine.state(run_id).values["workspace"])
        assert list(ws.iterdir()) == []
        assert not (engine.settings.artifacts_dir / run_id / "red-first").exists()
        assert [c for c in kit.calls if c[0] != "ready"] == []
        assert fake.count == 0
        assert _events(engine, run_id, "criteria_tests_written") == []
    finally:
        engine.close()


def test_the_template_main_dart() -> None:
    main = flutter_target.MAIN_DART
    assert "class FactoryApp extends StatelessWidget" in main
    assert "const FactoryApp({super.key});" in main
    assert "runApp(const FactoryApp())" in main
    assert "package:flutter/widgets.dart" in main
