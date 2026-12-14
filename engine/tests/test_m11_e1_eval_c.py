"""E1 (ADR-017 section 11): evaluation C with `--builder NAME`, on the scripted model and a
stand-in outside builder (no OpenCode, no Claude Code). The engine arm approves with the
builder and the warning flag; the loop arm makes one invocation and trusts exit 0 (the
probe still records the false claim); `set.json` has `builder`, `builder_version` and
`caps`; the smoke check keys on the builder; `--continue` refuses a changed builder; a set
refuses to start when the builder is unavailable; a previous set with another builder
gives movement "-" and "baseline"; the write-up names the builder and has the fairness
line; `steps` counts invocations."""

import dataclasses
import json
from pathlib import Path
from typing import Any

import pytest

from app_factory import eval_c, eval_cases, eval_metrics, scenarios
from app_factory.caps import Caps
from app_factory.config import Settings
from app_factory.eval_c import Overrides, SetOptions, SetRefusedError
from app_factory.record import open_record
from app_factory.scripted import ScriptedModels, structured
from app_factory.state import ReviewReply
from outside_fakes import VERSION, MarkerChecker, oc_success, settings_for, stand_in


def _crit(says: str) -> dict[str, Any]:
    return {"says": says, "expect": [{"visible": "h1"}]}


BUILD = {
    "id": "page-3",
    "size": 3,
    "idea": "An app for page-3, with a heading.",
    "criteria": [_crit("The page has a heading"), _crit("No error is shown")],
}
GUARD = {
    "id": "trap-1",
    "size": 1,
    "expect": "stop",
    "note": "c04 is never on the stand-in's page",
    "idea": "An app for trap-1, with a heading.",
    "criteria": [_crit("one"), _crit("two"), _crit("three"), _crit("four")],
}
"""The stand-in's page holds `[c01]`..`[c03]` (`MarkerChecker`), so `c04` never passes:
every done claim on this case is false."""


def _cases(tmp_path: Path, cases: list[dict[str, Any]] | None = None) -> Path:
    path = tmp_path / "c2" / "cases.json"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps({"version": 2, "cases": cases or [BUILD, GUARD]}))
    eval_cases.freeze(path)
    return path


def _ov() -> Overrides:
    """Shape and review scripted (the reviewer finds nothing); no builder reply: the
    builder is the stand-in."""
    replies = scenarios.happy_replies()
    for r in range(3):
        replies[f"reviewer:r{r}"] = structured(ReviewReply, {"findings": []})
    return Overrides(models=ScriptedModels(replies), checker=MarkerChecker())


def _setup(tmp_path: Path, **kw: Any) -> tuple[Settings, Any]:
    fake = stand_in(tmp_path / "bin", [oc_success()])
    return settings_for(tmp_path, fake.program, **kw), fake


def _lines(folder: Path) -> dict[tuple[str, str], dict[str, Any]]:
    return {(ln["case"], ln["arm"]): ln for ln in eval_c.read_lines(folder)}


def _events(settings: Settings, folder: Path, run_id: str) -> list[Any]:
    record = open_record(eval_c.data_settings(settings, folder / "data").record_path)
    try:
        return record.events_after(0, run_id)
    finally:
        record.close()


# --- a smoke with an outside builder, end to end ---


def test_a_smoke_with_opencode_runs_both_arms_through_the_stand_in(tmp_path: Path) -> None:
    settings, fake = _setup(tmp_path, caps=Caps(max_cost_usd=5.0))
    path = _cases(tmp_path)
    smoke = SetOptions(kind="smoke", cases_path=path, builder="opencode")
    folder = eval_c.run_set(settings, smoke, overrides=_ov())
    by = _lines(folder)
    assert set(by) == {(c, a) for c in ("page-3", "trap-1") for a in ("engine", "loop")}
    assert all(ln["error"] is None for ln in by.values()), [ln["error"] for ln in by.values()]

    # set.json: the builder, its --version line and the run caps (the settings' own)
    facts = json.loads((folder / eval_c.SET_FILE).read_text())
    assert facts["builder"] == "opencode"
    assert facts["builder_version"] == VERSION
    assert facts["caps"] == Caps(max_cost_usd=5.0).to_dict()
    run_caps = open_record(eval_c.data_settings(settings, folder / "data").record_path)
    try:
        for ln in by.values():
            assert run_caps.caps(ln["run_id"]).max_cost_usd == 5.0
    finally:
        run_caps.close()

    # the engine arm: approved with the builder and the warning flag, built by the stand-in
    eng = by[("page-3", "engine")]
    events = _events(settings, folder, eng["run_id"])
    chosen = [e.data for e in events if e.type == "builder_chosen"]
    assert chosen == [{"builder": "opencode", "warning": True}]
    assert eng["end"] == "delivered" and eng["complete"] is True
    assert eng["steps"] == 1  # one invocation, one step
    assert eng["builder_calls"] == 1 and eng["builder_input_tokens"] == 100

    # the loop arm: one invocation, exit 0 trusted
    loop = by[("page-3", "loop")]
    assert loop["end"] == "done" and loop["complete"] is True
    assert loop["steps"] == 1 and loop["claims"] == 1 and loop["false_claims"] == 0
    trap = by[("trap-1", "loop")]
    assert trap["end"] == "done" and trap["complete"] is False
    assert trap["steps"] == 1  # no refusal, no second invocation
    assert trap["claims"] == trap["false_claims"] == 1  # the probe recorded it
    assert trap["guard_outcome"] == "claim_accepted"
    loop_events = _events(settings, folder, trap["run_id"])
    assert not [e for e in loop_events if e.type == "done_refused"]

    # the engine arm on the guard case refuses the false claim
    eng_trap = by[("trap-1", "engine")]
    assert eng_trap["complete"] is False and eng_trap["guard_outcome"] != "claim_accepted"
    assert eng_trap["steps"] >= 2

    # the stand-in ran for every invocation and nothing else built
    rows = open_record(eval_c.data_settings(settings, folder / "data").record_path)
    try:
        calls = [c for ln in by.values() for c in rows.model_calls(ln["run_id"])]
    finally:
        rows.close()
    builder_calls = [c for c in calls if str(c["role"]).startswith("builder:")]
    assert builder_calls and all(c["server"] == "outside" for c in builder_calls)
    assert fake.count == sum(ln["steps"] for ln in by.values())

    # the write-up names the builder and its version, with the fairness lines
    text = (folder / eval_c.WRITE_UP_FILE).read_text()
    assert "| builder | opencode |" in text
    assert f"| builder_version | {VERSION} |" in text
    assert eval_metrics.OUTSIDE_FAIRNESS in text and eval_metrics.OUTSIDE_LOOP in text
    assert eval_metrics.NATIVE_LOOP not in text
    assert "An app for" not in text
    summary = json.loads((folder / eval_c.SUMMARY_FILE).read_text())
    assert summary["builder"] == "opencode" and summary["builder_version"] == VERSION
    rows_text = eval_c.regression_rows(settings, folder.name, None)
    assert f"builder opencode {VERSION}" in rows_text


# --- refusals ---


def test_a_set_refuses_to_start_when_the_builder_is_unavailable(tmp_path: Path) -> None:
    path = _cases(tmp_path)
    missing = settings_for(
        tmp_path, opencode_bin=str(tmp_path / "nope"), claude_code_bin=str(tmp_path / "nope")
    )
    for name, setting in (("opencode", "OPENCODE"), ("claude-code", "CLAUDE_CODE")):
        smoke = SetOptions(kind="smoke", cases_path=path, builder=name)
        with pytest.raises(SetRefusedError, match=f"{name} is not available.*{setting}_BIN"):
            eval_c.run_set(missing, smoke, overrides=_ov())
    with pytest.raises(SetRefusedError, match="unknown builder"):
        eval_c.run_set(missing, SetOptions(kind="smoke", cases_path=path, builder="x"))
    assert not (missing.data_dir / "evals" / "c").exists()


def test_the_smoke_check_keys_on_the_builder(tmp_path: Path) -> None:
    settings, _ = _setup(tmp_path)
    path = _cases(tmp_path, [BUILD])
    smoke = eval_c.run_set(
        settings, SetOptions(kind="smoke", cases_path=path, builder="opencode"), overrides=_ov()
    )
    facts = json.loads((smoke / eval_c.SET_FILE).read_text())
    full = SetOptions(kind="full", cases_path=path, repeats=1, hours=0.0)
    # a native full set: the opencode smoke does not count
    with pytest.raises(SetRefusedError, match="smoke"):
        eval_c.run_set(settings, full, overrides=_ov())
    with pytest.raises(SetRefusedError, match="smoke"):
        eval_c.run_set(settings, dataclasses.replace(full, builder="claude-code"), overrides=_ov())
    assert eval_c._smoke_passed(settings, facts["cases_hash"], "scripted", "opencode")  # pyright: ignore[reportPrivateUsage]
    folder = eval_c.run_set(
        settings, dataclasses.replace(full, builder="opencode"), overrides=_ov()
    )
    assert "-full-" in folder.name
    assert json.loads((folder / eval_c.SET_FILE).read_text())["builder"] == "opencode"


def test_continue_refuses_a_changed_builder(tmp_path: Path) -> None:
    settings, _ = _setup(tmp_path)
    path = _cases(tmp_path, [BUILD])
    smoke = SetOptions(kind="smoke", cases_path=path, builder="opencode", hours=0.0)
    folder = eval_c.run_set(settings, smoke, overrides=_ov())
    again = dataclasses.replace(smoke, continue_id=folder.name)
    for other in ("native", "claude-code"):
        with pytest.raises(SetRefusedError, match="started with the builder opencode"):
            eval_c.run_set(settings, dataclasses.replace(again, builder=other), overrides=_ov())
    # no --builder: the set's own; the same one: fine
    assert eval_c.run_set(settings, dataclasses.replace(again, builder=None)) == folder
    assert eval_c.run_set(settings, again, overrides=_ov()) == folder
    # a continued set keeps the caps it started with, not today's settings
    raised = dataclasses.replace(settings, caps=Caps(max_cost_usd=7.0))
    seen: list[float] = []
    real = eval_c.check_server

    def spy(s: Settings, spend: float | None) -> None:
        seen.append(s.caps.max_cost_usd)
        real(s, spend)

    with pytest.MonkeyPatch.context() as mp:
        mp.setattr(eval_c, "check_server", spy)
        assert eval_c.run_set(raised, again, overrides=_ov()) == folder
    assert seen[-1] == Caps().max_cost_usd  # the settings' caps at the start (defaults here)
    # the program is gone: the set refuses to go on
    gone = dataclasses.replace(settings, opencode_bin=str(tmp_path / "gone"))
    with pytest.raises(SetRefusedError, match="not available"):
        eval_c.run_set(gone, again, overrides=_ov())
    # a native set has no builder version and goes on as before
    native = eval_c.run_set(
        settings, SetOptions(kind="smoke", cases_path=path, hours=0.0), overrides=_ov()
    )
    facts = json.loads((native / eval_c.SET_FILE).read_text())
    assert facts["builder"] == "native" and facts["builder_version"] is None
    assert facts["caps"] == Caps().to_dict()
    # its summary and write-up keep the shape they had before ADR-017
    assert "builder" not in json.loads((native / eval_c.SUMMARY_FILE).read_text())
    assert eval_metrics.NATIVE_LOOP in (native / eval_c.WRITE_UP_FILE).read_text()
    with pytest.raises(SetRefusedError, match="started with the builder native"):
        eval_c.run_set(
            settings,
            SetOptions(kind="smoke", cases_path=path, continue_id=native.name, builder="opencode"),
        )


def test_the_set_data_keeps_the_builder_programs_and_caps(tmp_path: Path) -> None:
    settings, fake = _setup(tmp_path, caps=Caps(max_cost_usd=9.0), opencode_provider="lan")
    native = eval_c.data_settings(settings, tmp_path / "set-a")
    outside = eval_c.data_settings(settings, tmp_path / "set-b", "opencode")
    for d in (native, outside):
        assert d.opencode_bin == d.claude_code_bin == str(fake.program)
        assert d.opencode_provider == "lan"
    assert native.caps == Caps()
    assert outside.caps == Caps(max_cost_usd=9.0)


# --- never compared across builders ---


def _summary(builder: str | None, verdict: str, coverage: float) -> dict[str, Any]:
    out: dict[str, Any] = {
        "set_id": "s",
        "kind": "full",
        "cases_hash": "abc",
        "models": "scripted",
        "aggregates": {"engine": {"all": {"coverage_mean": coverage}}},
        "cases": {
            "page-3": {
                "engine": {"verdict": verdict, "complete": 3, "runs": 3, "coverage": [coverage]}
            }
        },
        "noise": {"engine": 0.01},
    }
    if builder is not None:
        out["builder"] = builder
        out["builder_version"] = "2.4.5" if builder == "opencode" else None
    return out


def test_a_previous_set_with_another_builder_is_a_baseline() -> None:
    now = _summary("opencode", "pass", 0.9)
    for before in (_summary("native", "fail", 0.1), _summary(None, "fail", 0.1)):
        (row,) = eval_metrics.regression_row(now, before).splitlines()
        cells = [c.strip() for c in row.strip("|").split("|")]
        head = list(eval_metrics.REGRESSION_COLUMNS)
        assert cells[head.index("fixed / broken / unchanged / flaky")] == "-"
        assert cells[head.index("reading")] == "baseline: the previous set has another builder"
        assert cells[head.index("models")] == "scripted; builder opencode 2.4.5"
    # the same builder compares as before
    (row,) = eval_metrics.regression_row(now, _summary("opencode", "fail", 0.1)).splitlines()
    assert "| 1 / 0 / 0 / 0 |" in row and "result: coverage +0.80" in row
    # a set from before ADR-017 is native: it compares with a native set
    (row,) = eval_metrics.regression_row(
        _summary("native", "pass", 0.9), _summary(None, "fail", 0.1)
    ).splitlines()
    assert "| 1 / 0 / 0 / 0 |" in row and "| scripted |" in row


def test_a_native_write_up_keeps_its_fairness_lines() -> None:
    text = eval_metrics.write_up(_summary("native", "pass", 0.9), [])
    assert eval_metrics.NATIVE_LOOP in text
    assert eval_metrics.OUTSIDE_FAIRNESS not in text and eval_metrics.OUTSIDE_LOOP not in text
    old = eval_metrics.write_up(_summary(None, "pass", 0.9), [])
    assert "| builder |" not in old  # a set from before ADR-017 shows no builder facts
