"""X5: a non-zero exit (ADR-017 section 5.2). Status `failed` with the fixed summary naming
the code, no retry of the stage, the probe still runs and its row is written, the calls
seen are booked; checks and review run; the fix round starts a new invocation whose
message holds the findings and failing checks."""

from pathlib import Path

from outside_fakes import (
    PASS_PAGE,
    TWO_PAGE,
    approve,
    engine_for,
    oc_step,
    oc_success,
    oc_text,
    outside_of,
    settings_for,
    stand_in,
    write_page,
)


def test_a_non_zero_exit_fails_the_build_and_the_fix_round_is_a_new_invocation(
    tmp_path: Path,
) -> None:
    plan = [
        [write_page(TWO_PAGE), oc_text("I gave up"), oc_step(100, 10, 0.001), ["exit", 3]],
        oc_success(PASS_PAGE),
    ]
    fake = stand_in(tmp_path / "bin", plan)
    engine = engine_for(settings_for(tmp_path, fake.program))
    try:
        run_id = engine.start("a shopping list")
        view = engine.answer(run_id, "spec", approve(), "t")
        assert view.waiting_for == "result"
        assert fake.count == 2  # one invocation per round, never retried in the round

        values = engine.state(run_id).values
        first, second = values["builds"]
        assert (first["round"], first["status"]) == (0, "failed")
        assert first["summary"] == "the outside builder exited with code 3"
        assert first["assumptions"] == []
        assert first["outside"]["invocations"][0]["exit"] == 3
        assert (second["round"], second["status"]) == (1, "done")

        builds = [(s.round, s.outcome) for s in engine.record.stages(run_id) if s.stage == "build"]
        assert builds == [(0, "ok"), (1, "ok")]  # no stage retry
        stages = [(s.stage, s.round) for s in engine.record.stages(run_id)]
        assert ("checks", 0) in stages and ("review", 0) in stages

        rows = engine.record.build_steps(run_id)
        assert [(r["round"], r["step"], r["probed"], r["passed"]) for r in rows] == [
            (0, 1, 1, 7),
            (1, 1, 1, 8),
        ]
        roles = [c["role"] for c in engine.record.model_calls(run_id) if c["stage"] == "build"]
        assert roles == ["builder:r0:o1:s1", "builder:r1:o1:s1"]

        fix = fake.inv(1)["message"]
        assert "<findings>" in fix
        failing = fix[fix.index("<failing checks>") : fix.index("</failing checks>")]
        assert "c03" in failing
        assert "<findings>" not in fake.inv(0)["message"]
        assert outside_of(engine, run_id)["invocations"][0]["exit"] == 0
    finally:
        engine.close()
