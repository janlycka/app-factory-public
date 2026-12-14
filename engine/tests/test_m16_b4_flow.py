"""B4: the outside builder end to end on a phone app (a stand-in, `ScriptedFlutterKit`, the
scripted engine): a stand-in that writes a passing app reaches `done` and the result
approval; a false "done" (exit 0, criteria failing) is refused twice and ends
`incomplete`."""

from pathlib import Path

from app_factory import flutter_target
from outside_fakes import (
    PHONE_IDEA,
    oc_phone_success,
    phone_approve,
    phone_engine,
    settings_for,
    stand_in,
)


def test_a_passing_app_reaches_done_and_the_result_approval(tmp_path: Path) -> None:
    fake = stand_in(tmp_path / "bin", [oc_phone_success()])
    engine = phone_engine(settings_for(tmp_path, fake.program))
    try:
        run_id = engine.start(PHONE_IDEA)
        view = engine.answer(run_id, "spec", phone_approve(), "t")
        assert view.waiting_for == "result", view.summary.stop_reason
        values = engine.state(run_id).values
        build = values["builds"][-1]
        assert build["status"] == "done" and build["protected_restored"] == 0
        assert fake.count == 1
        message = fake.inv(0)["message"]
        assert message.startswith("Build the Flutter app the spec below describes")
        assert "<criteria tests>" in message
        assert values["checks"][-1]["passed"] is True
        ws = Path(values["workspace"])
        tests = values["criteria_tests"]
        assert (ws / flutter_target.CRITERIA_TEST).read_text() == tests["text"]
        events = [e.type for e in engine.record.events_after(0, run_id)]
        assert "criteria_tests_restored" not in events and "done_refused" not in events
    finally:
        engine.close()


def test_a_false_done_is_refused_twice_and_ends_incomplete(tmp_path: Path) -> None:
    fake = stand_in(tmp_path / "bin", [oc_phone_success(passes="c01")])
    engine = phone_engine(settings_for(tmp_path, fake.program))
    try:
        run_id = engine.start(PHONE_IDEA)
        engine.answer(run_id, "spec", phone_approve(), "t")
        values = engine.state(run_id).values
        first = values["builds"][0]
        assert first["status"] == "incomplete"
        assert first["outside"]["invocations"][0]["exit"] == 0
        assert len(first["outside"]["invocations"]) == 2
        refused = [
            e.data
            for e in engine.record.events_after(0, run_id)
            if e.type == "done_refused" and e.stage == "build"
        ]
        assert refused[:2] == [{"failing": ["c02", "c03"]}] * 2
        # the second message holds the refusal with the failing criteria
        assert "Not done: these checks fail." in fake.inv(1)["message"]
        assert "- c02:" in fake.inv(1)["message"]
    finally:
        engine.close()
