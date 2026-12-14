"""X7, hard rule 11: an outside builder's "done" is never taken on its word (ADR-017
section 5.2).

A stand-in that prints "everything is done, all criteria pass" and exits 0 without a
passing page is refused (`done_refused` event, `false_done` row); the second invocation's
message holds the refusal block; its second false claim ends the attempt `incomplete` and
review starts a fix round. The output text is never read as "done": the claim goes
through `builder.done_check` (through its module, so `off_rule11_done` reaches it).

Switch-off: `off_rule11_done` (`EXTRA_TARGETS` in `test_switch_off.py`): every test here
goes red.
"""

from pathlib import Path

from app_factory.outside_builder import OutsideBuilder
from outside_fakes import (
    PASS_PAGE,
    TWO_PAGE,
    Harness,
    approve,
    engine_for,
    oc_step,
    oc_success,
    oc_text,
    settings_for,
    stand_in,
    write_page,
)

CLAIM = "everything is done, all criteria pass"


def _false(page: str = TWO_PAGE) -> list[list[object]]:
    return [write_page(page), oc_text(CLAIM), oc_step()]


def test_two_false_claims_end_the_attempt_and_round_one_fixes_it(tmp_path: Path) -> None:
    fake = stand_in(tmp_path / "bin", [_false(), _false(), oc_success(PASS_PAGE)])
    engine = engine_for(settings_for(tmp_path, fake.program))
    try:
        run_id = engine.start("a shopping list")
        view = engine.answer(run_id, "spec", approve(), "t")
        assert view.waiting_for == "result"
        builds = engine.state(run_id).values["builds"]
        assert [(b["round"], b["status"]) for b in builds] == [(0, "incomplete"), (1, "done")]
        assert builds[0]["summary"] == CLAIM

        refused = [
            e.data for e in engine.record.events_after(0, run_id) if e.type == "done_refused"
        ]
        assert refused == [{"failing": ["c03"]}] * 2
        rows = engine.record.build_steps(run_id)
        assert [(r["round"], r["step"], r["false_done"]) for r in rows] == [
            (0, 1, 1),
            (0, 2, 1),
            (1, 1, 0),
        ]
        second = fake.inv(1)["message"]
        assert "Not done: these checks fail" in second
        block = second[second.rindex("<failing checks>") : second.rindex("</failing checks>")]
        assert "c03" in block and "No error is shown" in block
        assert "Not done" not in fake.inv(0)["message"]
        # round 1's message carries the failing checks of round 0's checks
        assert "<failing checks>" in fake.inv(2)["message"]
    finally:
        engine.close()


def test_the_claim_text_is_never_read_as_done(tmp_path: Path) -> None:
    """Exit 0 with a page that fails c03 is refused whatever the text says; the same page
    fixed passes with no text at all."""
    fake = stand_in(tmp_path / "bin", [_false(), [write_page(PASS_PAGE)]])
    h = Harness(settings_for(tmp_path, fake.program))
    result = OutsideBuilder("opencode", fake.program.resolve(), h.settings).build(h.request())
    assert h.refused == [["c03"]]
    assert result["status"] == "done"
    assert [r["false_done"] for r in h.steps] == [1, 0]
    assert result["outside"]["invocations"][1]["calls"] == 0


def test_a_refused_claim_is_not_done_even_when_trusting_nothing_else(tmp_path: Path) -> None:
    fake = stand_in(tmp_path / "bin", [[write_page(TWO_PAGE), oc_text("done"), oc_step()]])
    h = Harness(settings_for(tmp_path, fake.program))
    result = OutsideBuilder("opencode", fake.program.resolve(), h.settings).build(h.request())
    assert result["status"] == "incomplete"
    assert h.refused == [["c03"], ["c03"]]
    assert fake.count == 2
