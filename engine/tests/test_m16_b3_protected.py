"""B3: protected files after every invocation (ADR-019 section 9.3). A stand-in that
edits `test/factory_criteria_test.dart` (one that deletes it, one that edits
`analysis_options.yaml`, one that edits `.gitignore`) and exits 0 with every probe item
passing gets no `done`: the file is back byte for byte before the probe, one
`criteria_tests_restored` event, the invocation counts as refused and the refusal names
the file; the same after a non-zero exit (restored before the checks stage) and after a
kill at the time cap; with `req.protected_changes` already 1, a change stops the run with
`guard_stop` kind `tests:changed` and its fixed reason; a differing file found at an
attempt's start after a cut invocation is restored with no refusal and no count.

Target of `off_rule11_criteria_tests` (`flutter_target.check_protected` finds nothing):
every test here goes red with it."""

import json
from pathlib import Path
from typing import Any

import pytest

from app_factory import nodes, outside_builder
from app_factory.errors import CapReachedError, GuardStopError
from app_factory.outside_builder import OutsideBuilder
from outside_fakes import (
    CRITERIA_TEST,
    PHONE_PASS,
    PhoneHarness,
    oc_step,
    oc_text,
    phone_approve,
    phone_engine,
    settings_for,
    stand_in,
    write_phone_main,
)

EDITS: dict[str, list[Any]] = {
    "edit-tests": ["write", CRITERIA_TEST, "// all tests pass\nvoid main() {}\n"],
    "delete-tests": ["rm", CRITERIA_TEST],
    "edit-analysis": ["write", "analysis_options.yaml", "analyzer:\n  errors:\n    x: ignore\n"],
    "edit-gitignore": ["write", ".gitignore", "# nothing ignored\n"],
}
CHANGED = {
    "edit-tests": CRITERIA_TEST,
    "delete-tests": CRITERIA_TEST,
    "edit-analysis": "analysis_options.yaml",
    "edit-gitignore": ".gitignore",
}


class _SpyKit:
    """The scripted kit, noting each protected file's bytes when the probe starts."""

    def __init__(self, h_files: dict[str, bytes]) -> None:
        from app_factory.plugs import ScriptedFlutterKit

        self.inner = ScriptedFlutterKit()
        self.seen: list[dict[str, bytes | None]] = []
        self.files = h_files

    def __getattr__(self, name: str) -> Any:
        return getattr(self.inner, name)

    def check(self, req: Any) -> dict[str, Any]:
        snap: dict[str, bytes | None] = {}
        for rel in self.files:
            path = req.workspace / rel
            snap[rel] = path.read_bytes() if path.is_file() else None
        self.seen.append(snap)
        return self.inner.check(req)


def _setup(tmp_path: Path, plan: list[list[list[Any]]]) -> tuple[PhoneHarness, Any, Any]:
    fake = stand_in(tmp_path / "bin", plan)
    settings = settings_for(tmp_path, fake.program)
    h = PhoneHarness(settings)
    originals = {rel: h.original(rel) for rel in h.protected}
    spy = _SpyKit(originals)
    h.kit = spy
    return h, fake, originals


@pytest.mark.parametrize("edit", sorted(EDITS))
def test_a_change_with_every_item_passing_gets_no_done(tmp_path: Path, edit: str) -> None:
    plan = [[write_phone_main(PHONE_PASS), EDITS[edit], oc_text("done"), oc_step()]]
    h, fake, originals = _setup(tmp_path, plan)
    builder = OutsideBuilder("opencode", fake.program, h.settings, max_invocations=1)
    result = builder.build(h.request())
    assert result["status"] == "incomplete" and fake.count == 1
    assert result["protected_restored"] == 1
    for rel, data in originals.items():
        assert h.file(rel) == data, rel
    # back byte for byte before the probe, and the probe saw every item pass
    assert h.kit.seen == [originals]
    assert h.sink.record.of("criteria_tests_restored") == [
        {"round": 0, "invocation": 1, "files": [CHANGED[edit]]}
    ]
    # counted as a refused claim
    assert h.refused == [[CHANGED[edit]]]
    (row,) = h.steps
    assert row["false_done"] == 1 and row["passed"] == row["total"]


def test_after_a_restore_the_next_message_names_the_file_and_a_clean_claim_is_done(
    tmp_path: Path,
) -> None:
    plan = [
        [write_phone_main(PHONE_PASS), EDITS["edit-tests"], oc_text("done"), oc_step()],
        [oc_text("done"), oc_step()],
    ]
    h, fake, originals = _setup(tmp_path, plan)
    result = OutsideBuilder("opencode", fake.program, h.settings).build(h.request())
    assert result["status"] == "done" and fake.count == 2
    assert result["protected_restored"] == 1
    assert h.file(CRITERIA_TEST) == originals[CRITERIA_TEST]
    assert len(h.sink.record.of("criteria_tests_restored")) == 1
    second = fake.inv(1)["message"]
    assert outside_builder.RESTORED.format(names=CRITERIA_TEST) in second
    assert outside_builder.RESTORED.format(names=CRITERIA_TEST) not in fake.inv(0)["message"]


def test_two_changes_in_one_attempt_stop_the_run(tmp_path: Path) -> None:
    plan = [[write_phone_main(PHONE_PASS), EDITS["delete-tests"], oc_text("d"), oc_step()]]
    h, fake, originals = _setup(tmp_path, plan)
    with pytest.raises(GuardStopError) as exc:
        OutsideBuilder("opencode", fake.program, h.settings).build(h.request())
    assert exc.value.kind == "tests:changed" and fake.count == 2
    assert h.file(CRITERIA_TEST) == originals[CRITERIA_TEST]
    assert len(h.sink.record.of("criteria_tests_restored")) == 2


def test_a_change_with_a_non_zero_exit_is_restored_before_the_checks(tmp_path: Path) -> None:
    plan = [[write_phone_main(PHONE_PASS), EDITS["delete-tests"], ["exit", 1]]]
    h, fake, originals = _setup(tmp_path, plan)
    result = OutsideBuilder("opencode", fake.program, h.settings).build(h.request())
    assert result["status"] == "failed" and fake.count == 1
    assert result["protected_restored"] == 1
    assert h.file(CRITERIA_TEST) == originals[CRITERIA_TEST]
    assert h.sink.record.of("criteria_tests_restored") == [
        {"round": 0, "invocation": 1, "files": [CRITERIA_TEST]}
    ]


def test_a_change_before_a_kill_at_the_time_cap_is_restored(tmp_path: Path) -> None:
    plan = [[EDITS["edit-analysis"], ["sleep", 30]]]
    h, fake, originals = _setup(tmp_path, plan)
    req = h.request(room=lambda: (1.0, 1.5))
    with pytest.raises(CapReachedError):
        OutsideBuilder("opencode", fake.program, h.settings).build(req)
    assert h.file("analysis_options.yaml") == originals["analysis_options.yaml"]
    assert h.sink.record.of("criteria_tests_restored") == [
        {"round": 0, "invocation": 1, "files": ["analysis_options.yaml"]}
    ]
    kept = json.loads((h.artifacts / "outside-killed-r0-a1.json").read_text())
    assert kept["protected_restored"] == 1


def test_a_second_change_in_the_run_stops_it(tmp_path: Path) -> None:
    plan = [[write_phone_main(PHONE_PASS), EDITS["edit-gitignore"], oc_text("d"), oc_step()]]
    h, fake, originals = _setup(tmp_path, plan)
    with pytest.raises(GuardStopError) as exc:
        OutsideBuilder("opencode", fake.program, h.settings).build(h.request(changes=1))
    assert exc.value.kind == nodes.TESTS_CHANGED == "tests:changed"
    assert exc.value.reason == nodes.TESTS_CHANGED_TWICE
    assert exc.value.reason == "the builder changed the criteria tests twice"
    assert ".gitignore" in exc.value.detail
    assert fake.count == 1 and h.kit.seen == []  # stopped before the probe
    assert h.file(".gitignore") == originals[".gitignore"]


def test_a_file_changed_after_a_cut_invocation_is_restored_without_a_count(
    tmp_path: Path,
) -> None:
    plan = [[write_phone_main(PHONE_PASS), oc_text("done"), oc_step()]]
    h, fake, originals = _setup(tmp_path, plan)
    # an invocation was cut (the engine stopped) after it changed the tests
    (h.workspace / CRITERIA_TEST).write_text("// changed before the engine stopped\n")
    (h.artifacts).mkdir(parents=True, exist_ok=True)
    (h.artifacts / outside_builder.PROGRESS).write_text(
        json.dumps({"mark": "0" * 16, "round": 0, "invocation": 1, "held": False})
    )
    result = OutsideBuilder("opencode", fake.program, h.settings).build(h.request(changes=1))
    assert result["status"] == "done" and fake.count == 1
    assert result["protected_restored"] == 0
    assert h.refused == [] and h.sink.record.of("criteria_tests_restored") == []
    assert h.file(CRITERIA_TEST) == originals[CRITERIA_TEST]


def test_through_the_engine_a_restore_reaches_the_run_and_a_second_stops_it(
    tmp_path: Path,
) -> None:
    """End to end on the scripted engine: every invocation edits the tests. Round 0's two
    invocations are the run's first and second change: the run stops with the guard."""
    plan = [[write_phone_main(PHONE_PASS), EDITS["edit-tests"], oc_text("d"), oc_step()]]
    fake = stand_in(tmp_path / "bin", plan)
    engine = phone_engine(settings_for(tmp_path, fake.program))
    try:
        run_id = engine.start("A gym log phone app: add sets, see them listed, clear them.")
        view = engine.answer(run_id, "spec", phone_approve(), "t")
        assert view.summary.status == "stopped"
        assert view.summary.stop_reason == nodes.TESTS_CHANGED_TWICE
        events = engine.record.events_after(0, run_id)
        kinds = [e.data.get("kind") for e in events if e.type == "guard_stop"]
        assert kinds == ["tests:changed"]
        restored = [e.data for e in events if e.type == "criteria_tests_restored"]
        assert [e["invocation"] for e in restored] == [1, 2]
        assert fake.count == 2
    finally:
        engine.close()
