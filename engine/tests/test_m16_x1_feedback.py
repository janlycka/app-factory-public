"""The next build gets feedback from the last full check run."""

from pathlib import Path
from typing import Any

import pytest

from app_factory import outside_builder
from app_factory.plugs import BuildRequest, CheckRequest, ScriptedFlutterKit
from outside_fakes import (
    PHONE_IDEA,
    MarkerChecker,
    approve,
    engine_for,
    oc_phone_success,
    oc_success,
    phone_approve,
    phone_engine,
    settings_for,
    stand_in,
    write_phone_main,
)

FEEDBACK = ["lib/main.dart:12 missing widget", "The first screen failed to build."]


class _PhoneChecks(ScriptedFlutterKit):
    def check(self, req: CheckRequest) -> dict[str, Any]:
        result = super().check(req)
        if req.only is None and not result["passed"]:
            result["feedback"] = FEEDBACK.copy()
        return result


class _WebChecks(MarkerChecker):
    def __init__(self, with_feedback: bool) -> None:
        super().__init__()
        self.with_feedback = with_feedback

    def check(self, req: CheckRequest) -> dict[str, Any]:
        result = super().check(req)
        if req.only is None and req.round == 0:
            result["passed"] = False
            console = next(item for item in result["items"] if item["name"] == "console-clean")
            console.update(passed=False, detail="error")
            if self.with_feedback:
                result["feedback"] = FEEDBACK.copy()
        return result


@pytest.fixture
def build_requests(monkeypatch: pytest.MonkeyPatch) -> list[BuildRequest]:
    requests: list[BuildRequest] = []
    build = outside_builder.OutsideBuilder.build

    def capture(plug: outside_builder.OutsideBuilder, req: BuildRequest) -> dict[str, Any]:
        requests.append(req)
        return build(plug, req)

    monkeypatch.setattr(outside_builder.OutsideBuilder, "build", capture)
    return requests


def test_phone_fix_round_gets_check_feedback(
    tmp_path: Path, build_requests: list[BuildRequest]
) -> None:
    first = oc_phone_success()
    first[0] = write_phone_main(fails="flutter-build-debug")
    fake = stand_in(tmp_path / "bin", [first, oc_phone_success()])
    engine = phone_engine(settings_for(tmp_path, fake.program), kit=_PhoneChecks())
    try:
        run_id = engine.start(PHONE_IDEA)
        view = engine.answer(run_id, "spec", phone_approve(), "t")
        assert view.waiting_for == "result", view.summary.stop_reason
        assert [(req.round, req.feedback) for req in build_requests] == [(0, []), (1, FEEDBACK)]
    finally:
        engine.close()


@pytest.mark.parametrize("with_feedback", [False, True])
def test_web_fix_round_uses_feedback_only_when_present(
    tmp_path: Path, build_requests: list[BuildRequest], with_feedback: bool
) -> None:
    fake = stand_in(tmp_path / "bin", [oc_success()])
    engine = engine_for(settings_for(tmp_path, fake.program), checker=_WebChecks(with_feedback))
    try:
        run_id = engine.start("A shopping list page")
        view = engine.answer(run_id, "spec", approve(), "t")
        assert view.waiting_for == "result", view.summary.stop_reason
        expected = FEEDBACK if with_feedback else []
        assert [(req.round, req.feedback) for req in build_requests] == [(0, []), (1, expected)]
    finally:
        engine.close()
