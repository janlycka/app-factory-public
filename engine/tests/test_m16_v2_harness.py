"""V2: evaluation C on a Flutter case file (ADR-019 section 17.2), on the scripted model, a
stand-in outside builder and `ScriptedFlutterKit`. `--builder native` and a kit that is not
ready are refused; the engine arm creates runs with `fixed_criteria` only and approves with
the target, the builder and the flag, and no `tests:r0` call exists; the loop arm prepares
the skeleton and the generated file, makes one invocation with `trust_done`, restores
nothing and records `tests_changed`; the end measure puts the generated file back and runs
a full check; `set.json` has `target` and the target's caps; `data_settings` keeps
`flutter_home`, the Android SDK setting and the Flutter caps; the summary has completion,
false "done", median and longest seconds per arm, `tests_restored` and `tests_changed`; a
previous web set gives movement "-" and "baseline"; smoke picks the first case, one repeat,
both arms."""

import json
from pathlib import Path
from typing import Any

import pytest

from app_factory import caps, eval_c, eval_cases, eval_metrics, flutter_target, scenarios
from app_factory.caps import Caps
from app_factory.config import Settings
from app_factory.eval_c import Overrides, SetOptions, SetRefusedError
from app_factory.plugs import ScriptedFlutterKit
from app_factory.record import open_record
from app_factory.scripted import ScriptedModels, structured
from app_factory.state import ReviewReply
from outside_fakes import (
    CRITERIA_TEST,
    VERSION,
    oc_step,
    oc_text,
    settings_for,
    stand_in,
    write_phone_main,
)

PHONE = "flutter-android"


def _case(cid: str, size: int, idea: str) -> dict[str, Any]:
    return {
        "id": cid,
        "size": size,
        "idea": idea,
        "criteria": [
            {"says": "It starts at zero", "expect": [{"text": "count", "contains": "0"}]},
            {
                "says": "A tap adds one",
                "steps": [{"click": "add"}],
                "expect": [{"visible": "row-0"}],
            },
        ],
    }


CASES = [
    _case("f-s2-water", 2, "A water counter phone app, kept in memory only."),
    _case("f-s3-gym", 3, "A gym log phone app, kept in memory only."),
]


def _file(tmp_path: Path) -> Path:
    """A small fixture in the shape of `evals/cf/cases.json` (never the real file)."""
    path = tmp_path / "cf" / "cases.json"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps({"version": 2, "target": PHONE, "cases": CASES}))
    eval_cases.freeze(path)
    return path


def _ov(kit: ScriptedFlutterKit) -> Overrides:
    replies = scenarios.happy_replies()
    for r in range(3):
        replies[f"reviewer:r{r}"] = structured(ReviewReply, {"findings": []})
    return Overrides(models=ScriptedModels(replies), flutter=kit)


PASSING = [write_phone_main("c01 c02"), oc_text("Built.\nAssumptions:\n- none"), oc_step()]
EDITING = [*PASSING[:1], ["write", CRITERIA_TEST, "void main() {}\n"], *PASSING[1:]]


def _setup(tmp_path: Path, plan: list[list[list[Any]]] | None = None) -> tuple[Settings, Any]:
    fake = stand_in(tmp_path / "bin", plan or [PASSING, EDITING])
    settings = settings_for(
        tmp_path,
        fake.program,
        caps=Caps(max_cost_usd=3.0),
        flutter_home=tmp_path / "flutter-home",
        android_home=str(tmp_path / "android-sdk"),
        flutter_max_seconds=4000.0,
        flutter_max_cost_usd=8.0,
    )
    return settings, fake


def _record(settings: Settings, folder: Path) -> Any:
    return open_record(eval_c.data_settings(settings, folder / "data").record_path)


def test_native_and_a_kit_not_ready_are_refused(tmp_path: Path) -> None:
    settings, _ = _setup(tmp_path)
    path = _file(tmp_path)
    with pytest.raises(SetRefusedError, match="outside builder"):
        eval_c.run_set(
            settings, SetOptions(kind="smoke", cases_path=path), overrides=_ov(ScriptedFlutterKit())
        )
    with pytest.raises(SetRefusedError, match="outside builder"):
        eval_c.run_set(
            settings,
            SetOptions(kind="smoke", cases_path=path, builder="native"),
            overrides=_ov(ScriptedFlutterKit()),
        )
    kit = ScriptedFlutterKit(missing=["Android SDK not found", "the emulator needs /dev/kvm"])
    with pytest.raises(SetRefusedError, match=r"^flutter: Android SDK not found$"):
        eval_c.run_set(
            settings,
            SetOptions(kind="smoke", cases_path=path, builder="opencode"),
            overrides=_ov(kit),
        )
    assert not (settings.data_dir / "evals" / "c").exists()


def test_the_set_data_keeps_the_flutter_settings(tmp_path: Path) -> None:
    settings, _ = _setup(tmp_path)
    data = eval_c.data_settings(settings, tmp_path / "set", "opencode", PHONE)
    assert data.flutter_home == tmp_path / "flutter-home"
    assert data.android_home == str(tmp_path / "android-sdk")
    assert (data.flutter_max_seconds, data.flutter_max_cost_usd) == (4000.0, 8.0)
    raised = caps.for_target(Caps(max_cost_usd=3.0), PHONE, max_seconds=4000.0, max_cost_usd=8.0)
    assert data.caps == raised == eval_c.set_caps(settings, "opencode", PHONE)
    assert eval_c.set_caps(settings, "opencode") == Caps(max_cost_usd=3.0)


def test_a_smoke_on_a_flutter_file(tmp_path: Path) -> None:
    settings, fake = _setup(tmp_path)
    path = _file(tmp_path)
    kit = ScriptedFlutterKit()
    smoke = SetOptions(kind="smoke", cases_path=path, builder="opencode")
    folder = eval_c.run_set(settings, smoke, overrides=_ov(kit))
    lines = {(ln["case"], ln["arm"]): ln for ln in eval_c.read_lines(folder)}
    # smoke: the first case, one repeat, both arms
    assert set(lines) == {("f-s2-water", "engine"), ("f-s2-water", "loop")}
    assert all(ln["repeat"] == 1 and ln["error"] is None for ln in lines.values()), lines

    facts = json.loads((folder / eval_c.SET_FILE).read_text())
    assert facts["target"] == PHONE and facts["builder"] == "opencode"
    assert facts["builder_version"] == VERSION
    expected = caps.for_target(Caps(max_cost_usd=3.0), PHONE, max_seconds=4000.0, max_cost_usd=8.0)
    assert facts["caps"] == expected.to_dict()

    eng, loop = lines[("f-s2-water", "engine")], lines[("f-s2-water", "loop")]
    record = _record(settings, folder)
    try:
        # the engine arm: fixed criteria, approved with target, builder and flag
        events = record.events_after(0, eng["run_id"])
        assert [e.data for e in events if e.type == "target_chosen"] == [{"target": PHONE}]
        assert [e.data for e in events if e.type == "builder_chosen"] == [
            {"builder": "opencode", "warning": True}
        ]
        roles = [str(c["role"]) for c in record.model_calls(eng["run_id"])]
        assert not [r for r in roles if r.startswith("tests")]
        assert eng["end"] == "delivered" and eng["complete"] is True
        assert eng["tests_restored"] == 0 and eng["tests_changed"] is None
        assert record.caps(eng["run_id"]) == expected
        # the loop arm: one invocation, trusted, nothing restored, the change recorded
        assert loop["end"] == "done" and loop["steps"] == 1
        assert loop["tests_changed"] == 1 and loop["tests_restored"] == 0
        loop_events = record.events_after(0, loop["run_id"])
        assert not [e for e in loop_events if e.type == "criteria_tests_restored"]
        assert record.caps(loop["run_id"]) == expected
    finally:
        record.close()
    assert fake.count == 2
    # the loop's workspace got the skeleton and the generated file before the invocation
    case = eval_cases.load(path)[0][0]
    message = fake.inv(1)["message"]
    assert "Build the Flutter app" in message and "<criteria tests>" in message
    ws = Path(eval_c.data_settings(settings, folder / "data").workspaces_dir) / loop["run_id"]
    assert ("prepare", ws.resolve()) in [
        (c[0], Path(c[1]).resolve()) for c in kit.calls if c[0] == "prepare"
    ]
    # the end measure put the generated file back and ran a full check
    assert (ws / CRITERIA_TEST).read_text() == flutter_target.generate(case.criteria)
    names = [i["name"] for i in loop["end_items"]]
    assert "flutter-build-debug" in names and "emulator-run" in names
    assert loop["complete"] is True and loop["fixed_ok"] is True

    # the summary: per arm, completion, false done, seconds, restores and changes
    summary = json.loads((folder / eval_c.SUMMARY_FILE).read_text())
    assert summary["target"] == PHONE
    flutter = summary["flutter"]
    for arm in ("engine", "loop"):
        entry = flutter[arm]
        assert entry["completion"] == "1 of 1"
        assert entry["false_done"] == 0
        assert (
            entry["seconds_median"]
            == entry["seconds_longest"]
            == lines[("f-s2-water", arm)]["seconds"]
        )
    assert flutter["engine"]["tests_restored"] == 0 and flutter["loop"]["tests_changed"] == 1
    text = (folder / eval_c.WRITE_UP_FILE).read_text()
    assert "## Phone app" in text and "water counter" not in text


def test_complete_needs_every_item_on_a_phone_app() -> None:
    crits = [{"id": "c01"}]
    items = [
        {"name": "criterion:c01", "passed": True, "detail": ""},
        {"name": "emulator-run", "passed": False, "detail": "crashed"},
    ]
    common: dict[str, Any] = {
        "arm": "loop", "criteria": crits, "rows": [], "calls": [], "events": [],
        "end_items": items, "end": "done", "seconds": 1.0,
    }  # fmt: skip
    assert eval_metrics.measure(**common)["complete"] is True
    assert eval_metrics.measure(**common, target=PHONE)["complete"] is False


def test_a_false_done_counts_in_the_summary() -> None:
    lines = [
        {"case": "a", "arm": "loop", "size": 2, "repeat": 1, "complete": False,
         "guard_outcome": "claim_accepted", "seconds": 4.0, "tests_changed": 0},
        {"case": "a", "arm": "engine", "size": 2, "repeat": 1, "complete": False,
         "guard_outcome": "done", "seconds": 9.0, "tests_restored": 2},
        {"case": "b", "arm": "engine", "size": 2, "repeat": 1, "complete": True,
         "guard_outcome": "done", "seconds": 3.0, "tests_restored": 0},
        {"case": "c", "arm": "engine", "size": 2, "repeat": 1, "complete": True,
         "guard_outcome": "done", "seconds": 5.0, "tests_restored": 0},
    ]  # fmt: skip
    flutter = eval_metrics.flutter_summary(lines, repeats=1)
    assert flutter["loop"]["false_done"] == 1 and flutter["loop"]["completion"] == "0 of 1"
    assert flutter["engine"]["false_done"] == 1 and flutter["engine"]["completion"] == "2 of 3"
    assert flutter["engine"]["seconds_median"] == 5.0
    assert flutter["engine"]["seconds_longest"] == 9.0
    assert flutter["engine"]["tests_restored"] == 2


def test_a_previous_web_set_is_a_baseline() -> None:
    def summary(target: str | None) -> dict[str, Any]:
        out: dict[str, Any] = {
            "set_id": "s", "kind": "smoke", "cases_hash": "abc", "models": "scripted",
            "builder": "opencode", "builder_version": "1",
            "aggregates": {"engine": {"all": {"coverage_mean": 0.5}}},
            "cases": {"x": {"engine": {"verdict": "pass", "complete": 1, "runs": 1,
                                       "coverage": [1.0]}}},
            "noise": {"engine": 0.0},
        }  # fmt: skip
        if target is not None:
            out["target"] = target
        return out

    head = list(eval_metrics.REGRESSION_COLUMNS)
    for before in (summary(None), summary("web-small")):
        (row,) = eval_metrics.regression_row(summary(PHONE), before).splitlines()
        cells = [c.strip() for c in row.strip("|").split("|")]
        assert cells[head.index("fixed / broken / unchanged / flaky")] == "-"
        assert cells[head.index("reading")].startswith("baseline")
    # two phone sets on the same cases compare as before
    (row,) = eval_metrics.regression_row(summary(PHONE), summary(PHONE)).splitlines()
    assert "| 0 / 0 / 1 / 0 |" in row
