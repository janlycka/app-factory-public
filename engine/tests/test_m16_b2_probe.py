"""B2: the probe for a phone app (ADR-019 section 9.4) runs after an invocation that
exited 0 and not after a non-zero exit (the checks stage follows); the guard's `stall`
counts probed invocations only; `loop:file` and `loop:call` still work over the run."""

from pathlib import Path

import pytest

from app_factory import check_names, outside_builder
from app_factory.errors import GuardStopError
from app_factory.outside_builder import OutsideBuilder
from outside_fakes import (
    PHONE_PASS,
    PhoneHarness,
    oc_phone_success,
    oc_step,
    oc_text,
    settings_for,
    stand_in,
    write_phone_main,
)


def _probes(h: PhoneHarness) -> int:
    return sum(1 for c in h.kit.calls if c == ("check", check_names.PROBE))


def test_the_probe_runs_after_exit_0_only(tmp_path: Path) -> None:
    fake = stand_in(tmp_path / "bin", [[write_phone_main(PHONE_PASS), oc_step(), ["exit", 2]]])
    settings = settings_for(tmp_path, fake.program)
    h = PhoneHarness(settings)
    result = OutsideBuilder("opencode", fake.program, settings).build(h.request())
    assert result["status"] == "failed" and "code 2" in result["summary"]
    assert fake.count == 1 and _probes(h) == 0
    (row,) = h.steps
    assert row["probed"] is False and row["passed"] is None
    assert result["outside"]["trace"][0]["passing"] is None

    fake = stand_in(tmp_path / "bin2", [oc_phone_success(PHONE_PASS)])
    settings = settings_for(tmp_path / "b", fake.program)
    h = PhoneHarness(settings)
    result = OutsideBuilder("opencode", fake.program, settings).build(h.request())
    assert result["status"] == "done" and _probes(h) == 1
    assert h.steps[-1]["probed"] is True and result["protected_restored"] == 0


PROBED = {
    "message": "m",
    "changed": {},
    "passing": ["criterion:c01", "flutter-analyze", "flutter-test", "pub-get"],
    "failed": [["criterion:c02", "failed"], ["criterion:c03", "failed"]],
    "total": 6,
}
UNPROBED = {"message": "m", "changed": {}, "passing": None, "failed": [], "total": None}


def _distinct(facts: list[dict[str, object]]) -> list[dict[str, object]]:
    """Copies with a message of their own (no `loop:call`)."""
    return [{**f, "message": f"m{i}"} for i, f in enumerate(facts)]


def _stall_run(tmp_path: Path, earlier: list[dict[str, object]]) -> dict[str, object]:
    fake = stand_in(tmp_path / "bin", [[write_phone_main("c01"), oc_text("x"), oc_step()]])
    settings = settings_for(tmp_path, fake.program)
    h = PhoneHarness(settings)
    builder = OutsideBuilder("opencode", fake.program, settings, earlier=earlier)
    return builder.build(h.request(stall_steps=3))


def test_stall_counts_probed_invocations_only(tmp_path: Path) -> None:
    """With `stall_steps` 3: one probed and two unprobed earlier invocations, then two
    probed ones without a new item, go on (unprobed ones would make it four); three
    probed earlier ones and one more stop it."""
    result = _stall_run(tmp_path / "a", _distinct([PROBED, UNPROBED, UNPROBED]))
    assert result["status"] == "incomplete"  # refused twice, not stopped by the stall
    with pytest.raises(GuardStopError) as exc:
        _stall_run(tmp_path / "b", _distinct([PROBED, PROBED, PROBED]))
    assert exc.value.kind == "stall"


def test_loop_file_works_over_unprobed_invocations(tmp_path: Path) -> None:
    """Invocations that exit non-zero (not probed) still feed the run's trace: a file that
    goes back to an earlier content twice stops the build with `loop:file`."""
    plan = [[write_phone_main(v), oc_step(), ["exit", 1]] for v in ("c01", "c02", "c01", "c02")]
    fake = stand_in(tmp_path / "bin", plan)
    settings = settings_for(tmp_path, fake.program)
    h = PhoneHarness(settings)
    earlier: list[dict[str, object]] = []
    for rnd in range(3):
        result = OutsideBuilder("opencode", fake.program, settings, earlier=earlier).build(
            h.request(round=rnd)
        )
        assert result["status"] == "failed"
        earlier += result["outside"]["trace"]
    with pytest.raises(GuardStopError) as exc:
        OutsideBuilder("opencode", fake.program, settings, earlier=earlier).build(
            h.request(round=3)
        )
    assert exc.value.kind == "loop:file"
    assert _probes(h) == 0


def test_loop_call_works_over_unprobed_invocations(tmp_path: Path) -> None:
    """The same message three times with no changed file between (each exit non-zero, no
    probe) stops with `loop:call`."""
    fake = stand_in(tmp_path / "bin", [[oc_step(), ["exit", 1]]])
    settings = settings_for(tmp_path, fake.program)
    h = PhoneHarness(settings)
    earlier: list[dict[str, object]] = []
    for _ in range(2):
        result = OutsideBuilder("opencode", fake.program, settings, earlier=earlier).build(
            h.request()
        )
        earlier += result["outside"]["trace"]
    with pytest.raises(GuardStopError) as exc:
        OutsideBuilder("opencode", fake.program, settings, earlier=earlier).build(h.request())
    assert exc.value.kind == "loop:call"
    assert _probes(h) == 0 and outside_builder.flutter_target.TARGET == "flutter-android"
