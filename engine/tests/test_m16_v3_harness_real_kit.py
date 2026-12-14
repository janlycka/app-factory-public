"""V3: V2's smoke with the real `LiveFlutterKit` on the fake executables of
`flutter_fakes.py` (task 2), end measure included: the sandbox argv, the protected checks,
the emulator guard and the screenshot go through the real code. No real Flutter, `adb`,
emulator or `bwrap` runs; the outside builder is a stand-in (LessonsLearned M6a: the seam
between tasks 2 and 3 is tested with real pieces on both sides)."""

import dataclasses
import json
from pathlib import Path

import pytest

from app_factory import criteria, eval_c, flutter_env, flutter_target
from app_factory.caps import Caps
from app_factory.eval_c import SetOptions
from app_factory.flutter_checks import LiveFlutterKit
from app_factory.record import open_record
from flutter_fakes import make_machine
from outside_fakes import CRITERIA_TEST, stand_in
from test_m16_v2_harness import EDITING, PASSING, _file, _ov


def test_a_smoke_through_the_real_kit(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    m = make_machine(tmp_path / "m", monkeypatch, tool={"test:criteria": {"pass": "all"}})
    fake = stand_in(tmp_path / "bin", [PASSING, EDITING])
    settings = dataclasses.replace(
        m.settings,
        opencode_bin=str(fake.program),
        caps=Caps(max_cost_usd=3.0),
    )
    path = _file(tmp_path)
    kit = LiveFlutterKit()
    smoke = SetOptions(kind="smoke", cases_path=path, builder="opencode")
    folder = eval_c.run_set(settings, smoke, overrides=_ov(kit))  # type: ignore[arg-type]

    lines = {(ln["case"], ln["arm"]): ln for ln in eval_c.read_lines(folder)}
    assert set(lines) == {("f-s2-water", "engine"), ("f-s2-water", "loop")}
    assert all(ln["error"] is None for ln in lines.values()), lines
    eng, loop = lines[("f-s2-water", "engine")], lines[("f-s2-water", "loop")]

    # the engine arm: red first, the probe and the checks went through the real kit
    assert eng["end"] == "delivered" and eng["complete"] is True
    assert eng["tests_restored"] == 0
    # the loop arm: the builder changed the criteria file; nothing was restored in it,
    # and the end measure put the generated file back before its full check
    assert loop["end"] == "done" and loop["tests_changed"] == 1
    assert loop["complete"] is True
    data = eval_c.data_settings(settings, folder / "data", "opencode", flutter_target.TARGET)
    ws = data.workspaces_dir / loop["run_id"]
    case_criteria = json.loads(path.read_text())["cases"][0]["criteria"]
    fixed = criteria.validate_fixed(case_criteria, target=criteria.PHONE)
    assert (ws / CRITERIA_TEST).read_text() == flutter_target.generate(fixed)
    for ln in (eng, loop):
        names = [i["name"] for i in ln["end_items"]]
        assert names[:2] == ["pub-get", "flutter-analyze"]
        assert "flutter-build-debug" in names and "emulator-run" in names
        assert all(i["passed"] for i in ln["end_items"]), ln["end_items"]
    record = open_record(data.record_path)
    try:
        events = record.events_after(0, loop["run_id"])
        assert not [e for e in events if e.type == "criteria_tests_restored"]
    finally:
        record.close()

    # every Flutter command ran in the fake bwrap, through the snapshot, never bin/flutter
    keys = m.commands()
    assert "create" in keys and "test:criteria" in keys and "build" in keys
    calls = [c for c in m.bwrap_calls() if "--" in c["argv"]]  # not the ready probe
    assert len(calls) >= len(keys) and all("--unshare-all" in c["argv"] for c in calls)
    assert all(str(m.sdk / "bin" / "flutter") not in c["argv"] for c in calls)
    # the emulator guard asked the device before install, and a screenshot was kept
    adb = [" ".join(a) for a in m.adb_calls()]
    guard = next(i for i, a in enumerate(adb) if "getprop ro.kernel.qemu" in a)
    install = next(i for i, a in enumerate(adb) if " install " in f" {a} ")
    assert guard < install
    shots = list(data.artifacts_dir.glob("*/end/screenshot-r0.png"))
    assert len(shots) == 2 and all(s.read_bytes().startswith(b"\x89PNG") for s in shots)
    assert flutter_env.KVM.exists()
    assert fake.count == 2
