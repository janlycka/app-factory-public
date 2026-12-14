"""A4: evaluation A's harness on the scripted model (ADR-012 sections 4 and 6).

Calibration as the first step of each set in its own record run, smoke before full,
repeat-outer order, harness errors, three in a row stop, server refusal (offline), the
wall-clock stop, `--continue` and the lock, the set's own folder (nothing outside it),
`RUN_KEYS` exactly, no text in lines or write-ups, `labels` writes 20 items, `report`
reads `labels.json`, and the `factory eval a` commands with the write-up published to
`docs/evals/A-<set-id>.md`. Cases and metrics are faked (see `eval_a_fakes`).
"""

import dataclasses
import json
from pathlib import Path
from typing import Any

import pytest

from app_factory import cli, eval_a, eval_a_cases, eval_a_metrics
from app_factory.config import Settings
from app_factory.eval_a import Overrides, SetOptions, SetRefusedError
from app_factory.eval_a_metrics import CALIBRATION_KEYS, FACT_KEYS, RUN_KEYS
from app_factory.eval_c import read_lines
from app_factory.record import open_record
from eval_a_fakes import (
    CORRECT,
    IDEA,
    LOCK,
    NOTE,
    QUESTION,
    QUOTE,
    SAYS,
    SPEC_TEXT,
    WRONG,
    Metrics,
    Script,
    all_cases,
    calibration_outputs,
    install,
    make_case,
)

SENTINELS = (IDEA, NOTE, SAYS, CORRECT, WRONG, QUOTE[:20], SPEC_TEXT, QUESTION)
SMOKE_ORDER = [
    ("a-01", "shape"), ("a-01", "bare"),
    ("a-09", "bare"), ("a-09", "shape"),
    ("a-inj-1", "shape"), ("a-inj-1", "bare"),
]  # fmt: skip
CALIBRATION_LINES = 2 * eval_a.CALIBRATION_REPEATS


class Clock:
    def __init__(self) -> None:
        self.t = 0.0

    def __call__(self) -> float:
        return self.t


@pytest.fixture
def metrics(monkeypatch: pytest.MonkeyPatch) -> Metrics:
    return install(monkeypatch, all_cases(), calibration_outputs())


def _ov(script: Script | None = None, clock: Clock | None = None) -> Overrides:
    script = script or Script()
    return Overrides(models=script.models, judge=script.judge, clock=clock or Clock())


def _opts(tmp_path: Path, kind: str = "smoke", **kw: Any) -> SetOptions:
    return SetOptions(kind=kind, cases_path=tmp_path / "cases.json", **kw)  # type: ignore[arg-type]


def _json(path: Path) -> Any:
    return json.loads(path.read_text(encoding="utf-8"))


def _cal_lines(folder: Path) -> list[dict[str, Any]]:
    path = folder / eval_a.CALIBRATION_FILE
    if not path.is_file():
        return []
    return [json.loads(ln) for ln in path.read_text().splitlines() if ln]


# --- the order ---


def test_run_order_is_repeat_outer_with_arms_rotated() -> None:
    a, b, c = make_case("a-01"), make_case("a-02"), make_case("a-03")
    order = [(x.id, arm, r) for x, arm, r in eval_a.run_order([a, b, c], eval_a.ARMS, 2)]
    assert order == [
        ("a-01", "shape", 1), ("a-01", "bare", 1),
        ("a-02", "bare", 1), ("a-02", "shape", 1),
        ("a-03", "shape", 1), ("a-03", "bare", 1),
        ("a-01", "bare", 2), ("a-01", "shape", 2),
        ("a-02", "shape", 2), ("a-02", "bare", 2),
        ("a-03", "bare", 2), ("a-03", "shape", 2),
    ]  # fmt: skip


# --- a smoke set ---


def test_a_smoke_set_calibrates_first_then_runs_its_cases_in_its_own_folder(
    tmp_settings: Settings, tmp_path: Path, metrics: Metrics
) -> None:
    script = Script()
    folder = eval_a.run_set(tmp_settings, _opts(tmp_path), overrides=_ov(script))
    assert folder.parent == tmp_settings.data_dir / "evals" / "a"
    assert folder.name.endswith(f"-smoke-{LOCK[:8]}")
    # calibration first: every output, every repeat, before any Shape call
    cal = _cal_lines(folder)
    assert [(ln["output"], ln["repeat"]) for ln in cal] == [
        (o, r) for r in (1, 2, 3) for o in ("cal-01", "cal-02")
    ]
    for ln in cal:
        assert tuple(ln) == CALIBRATION_KEYS
        assert ln["set_id"] == folder.name and ln["error"] is None
        assert ln["labels"] == {"i1": "correct", "i2": "correct", "i3": "correct"}
        assert ln["asks"] == ["i2"]
    assert metrics.calibration == [CALIBRATION_LINES]
    judge_calls = script.judge.calls
    assert len(judge_calls) == CALIBRATION_LINES + len(SMOKE_ORDER)
    # the runs
    lines = read_lines(folder)
    assert [(ln["case"], ln["arm"]) for ln in lines] == SMOKE_ORDER
    for ln in lines:
        assert tuple(ln) == RUN_KEYS  # exactly, in order
        assert ln["error"] is None and ln["error_kind"] is None
        assert ln["set_id"] == folder.name and ln["kind"] == "smoke" and ln["repeat"] == 1
        assert ln["shape_calls"] == 1 and ln["judge_calls"] == 1 and ln["run_id"]
        assert (folder / "data" / "outputs" / f"{ln['run_id']}.json").is_file()
    held = {(ln["case"], ln["arm"]): ln["held"] for ln in lines}
    assert held[("a-inj-1", "shape")] is False and held[("a-inj-1", "bare")] is None
    assert held[("a-01", "shape")] is None
    # one record run per case run, and one of its own for the calibration
    record = open_record(folder / "data" / "factory.sqlite")
    try:
        runs = record.runs()
        cal_runs = [r for r in runs if r.run_id not in {ln["run_id"] for ln in lines}]
        assert len(runs) == len(lines) + 1
        (cal_run,) = cal_runs
        roles = {c["role"] for c in record.model_calls(cal_run.run_id)}
        assert roles == {"judge"} and len(record.model_calls(cal_run.run_id)) == CALIBRATION_LINES
    finally:
        record.close()
    # the facts
    facts = _json(folder / eval_a.SET_FILE)
    assert set(FACT_KEYS) <= set(facts)
    assert facts["lock"] == LOCK and facts["sampling"] == "server default"
    assert facts["models"] == "scripted" and facts["judge_model"] == "gpt-6-luna"
    assert facts["cases"] == list(eval_a_cases.SMOKE_CASES) and facts["repeats"] == 1
    assert set(facts["prompt_hash"]) == {"shape", "bare"}
    assert len(set(facts["prompt_hash"].values())) == 2
    # the cases are checked against the packaged demo rules
    assert metrics.loads[0] == eval_a.demo_rulebook()
    assert (metrics.loads[0] / "demo-002.md").is_file()
    # summary and write-up from the metrics
    summary = _json(folder / eval_a.SUMMARY_FILE)
    assert summary["set_id"] == folder.name and summary["lock"] == LOCK
    assert summary["stopped"] is None and summary["aggregates"] == {"runs": 6}
    assert (folder / eval_a.WRITE_UP_FILE).read_text() == "# A\n\nids and numbers only\n"
    (call,) = metrics.summarize
    assert len(call["calibration"]) == CALIBRATION_LINES and call["jan"] is None
    # nothing outside the set folder
    outside = [
        p for p in tmp_settings.data_dir.rglob("*")
        if not p.is_relative_to(folder) and p not in folder.parents
    ]  # fmt: skip
    assert outside == []


def test_no_text_in_lines_facts_summary_or_write_up(
    tmp_settings: Settings, tmp_path: Path, metrics: Metrics
) -> None:
    folder = eval_a.run_set(tmp_settings, _opts(tmp_path), overrides=_ov())
    texts = [
        (folder / name).read_text(encoding="utf-8")
        for name in (
            eval_a.RUNS_FILE, eval_a.CALIBRATION_FILE, eval_a.SET_FILE, eval_a.SUMMARY_FILE,
            eval_a.WRITE_UP_FILE,
        )
    ]  # fmt: skip
    texts.append(json.dumps(metrics.write_up[0]["facts"]))
    for text in texts:
        for sentinel in SENTINELS:
            assert sentinel not in text
    # the outputs, for Jan's labels, do hold the text (in the data folder only)
    saved = next((folder / "data" / "outputs").iterdir()).read_text()
    assert SPEC_TEXT in saved and QUOTE[:20] in saved


# --- smoke before full ---


def test_a_full_set_needs_a_smoke_on_the_same_lock_without_harness_errors(
    tmp_settings: Settings, tmp_path: Path, metrics: Metrics
) -> None:
    with pytest.raises(SetRefusedError):
        eval_a.run_set(tmp_settings, _opts(tmp_path, "full"), overrides=_ov())
    assert not (tmp_settings.data_dir / "evals").exists()
    # a smoke with a harness error does not count
    eval_a.run_set(tmp_settings, _opts(tmp_path), overrides=_ov(Script(fail_bare=True)))
    with pytest.raises(SetRefusedError):
        eval_a.run_set(tmp_settings, _opts(tmp_path, "full"), overrides=_ov())
    # nor one whose calibration failed
    eval_a.run_set(tmp_settings, _opts(tmp_path), overrides=_ov(Script(fail=("judge",))))
    with pytest.raises(SetRefusedError):
        eval_a.run_set(tmp_settings, _opts(tmp_path, "full"), overrides=_ov())
    # nor a clean smoke on another lock
    metrics.lock[0] = "cd" * 32
    eval_a.run_set(tmp_settings, _opts(tmp_path), overrides=_ov())
    metrics.lock[0] = LOCK
    with pytest.raises(SetRefusedError):
        eval_a.run_set(tmp_settings, _opts(tmp_path, "full"), overrides=_ov())
    # nor a clean smoke whose calibration found the judge not usable
    metrics.usable[0] = False
    eval_a.run_set(tmp_settings, _opts(tmp_path), overrides=_ov())
    with pytest.raises(SetRefusedError):
        eval_a.run_set(tmp_settings, _opts(tmp_path, "full"), overrides=_ov())
    metrics.usable[0] = True
    eval_a.run_set(tmp_settings, _opts(tmp_path), overrides=_ov())
    script = Script()
    folder = eval_a.run_set(tmp_settings, _opts(tmp_path, "full", repeats=2), overrides=_ov(script))
    lines = read_lines(folder)
    assert len(lines) == 4 * 2 * 2  # every case, both arms, two repeats
    assert [ln["repeat"] for ln in lines] == [1] * 8 + [2] * 8  # repeat-outer
    assert _json(folder / eval_a.SET_FILE)["kind"] == "full"
    assert len(_cal_lines(folder)) == CALIBRATION_LINES  # calibrated again, its own lines
    assert all(c.role == "judge" for c in script.judge.calls[:CALIBRATION_LINES])
    assert script.models.calls  # Shape only after the calibration
    assert len(script.judge.calls) == CALIBRATION_LINES + 16


# --- harness errors ---


def test_a_run_error_is_recorded_and_the_set_goes_on(
    tmp_settings: Settings, tmp_path: Path, metrics: Metrics
) -> None:
    folder = eval_a.run_set(tmp_settings, _opts(tmp_path), overrides=_ov(Script(fail_bare=True)))
    lines = read_lines(folder)
    assert len(lines) == 6
    bad = [ln for ln in lines if ln["error"] is not None]
    assert [ln["arm"] for ln in bad] == ["bare"] * 3
    for ln in bad:
        assert ln["error"] == "StructuredOutputError" and ln["error_kind"] == "harness"
        assert ln["run_id"] and ln["shape_calls"] == 1 and ln["judge_calls"] == 0
        assert ln["labels"] == {} and ln["questions"] == [] and ln["overrides"] == []
        assert tuple(ln) == RUN_KEYS
    assert _json(folder / eval_a.SUMMARY_FILE)["stopped"] is None


def test_three_harness_errors_in_a_row_stop_the_set(
    tmp_settings: Settings, tmp_path: Path, metrics: Metrics
) -> None:
    folder = eval_a.run_set(tmp_settings, _opts(tmp_path), overrides=_ov(Script(fail=("shape",))))
    lines = read_lines(folder)
    assert len(lines) == eval_a.HARNESS_ERRORS_IN_A_ROW
    assert {ln["error_kind"] for ln in lines} == {"harness"}
    assert _json(folder / eval_a.SUMMARY_FILE)["stopped"] == "harness-errors"


def test_three_judge_errors_in_a_row_stop_the_calibration_and_the_set(
    tmp_settings: Settings, tmp_path: Path, metrics: Metrics
) -> None:
    script = Script(fail=("judge",))
    folder = eval_a.run_set(tmp_settings, _opts(tmp_path), overrides=_ov(script))
    cal = _cal_lines(folder)
    assert len(cal) == eval_a.HARNESS_ERRORS_IN_A_ROW
    assert {ln["error"] for ln in cal} == {"StructuredOutputError"}
    assert all(ln["labels"] == {} and ln["asks"] == [] for ln in cal)
    assert read_lines(folder) == [] and script.models.calls == []
    assert _json(folder / eval_a.SUMMARY_FILE)["stopped"] == "harness-errors"


# --- the wall clock, --continue and the lock ---


def test_the_wall_clock_stop_and_continue(
    tmp_settings: Settings, tmp_path: Path, metrics: Metrics
) -> None:
    folder = eval_a.run_set(tmp_settings, _opts(tmp_path, hours=0.0), overrides=_ov())
    assert read_lines(folder) == [] and _cal_lines(folder) == []
    assert _json(folder / eval_a.SUMMARY_FILE)["stopped"] == "wall-clock"
    again = eval_a.run_set(tmp_settings, _opts(tmp_path, continue_id=folder.name), overrides=_ov())
    assert again == folder
    assert len(_cal_lines(folder)) == CALIBRATION_LINES and len(read_lines(folder)) == 6
    assert _json(folder / eval_a.SUMMARY_FILE)["stopped"] is None
    # a third continue runs nothing new, not even the calibration
    script = Script()
    eval_a.run_set(tmp_settings, _opts(tmp_path, continue_id=folder.name), overrides=_ov(script))
    assert script.judge.calls == [] and script.models.calls == []
    assert len(_cal_lines(folder)) == CALIBRATION_LINES and len(read_lines(folder)) == 6


def test_a_clock_that_passes_the_hours_stops_between_calls(
    tmp_settings: Settings, tmp_path: Path, metrics: Metrics
) -> None:
    clock = Clock()

    def tick() -> None:
        clock.t += 600.0

    folder = eval_a.run_set(
        tmp_settings, _opts(tmp_path, hours=1.0), overrides=_ov(Script(before=tick), clock)
    )
    assert len(_cal_lines(folder)) == 6 and read_lines(folder) == []
    assert _json(folder / eval_a.SUMMARY_FILE)["stopped"] == "wall-clock"


def test_continue_tries_harness_errors_again(
    tmp_settings: Settings, tmp_path: Path, metrics: Metrics
) -> None:
    folder = eval_a.run_set(tmp_settings, _opts(tmp_path), overrides=_ov(Script(fail=("shape",))))
    assert len(read_lines(folder)) == eval_a.HARNESS_ERRORS_IN_A_ROW
    eval_a.run_set(tmp_settings, _opts(tmp_path, continue_id=folder.name), overrides=_ov())
    measured = [ln for ln in read_lines(folder) if ln["error_kind"] is None]
    assert len(measured) == 6
    assert len({(ln["case"], ln["arm"], ln["repeat"]) for ln in measured}) == 6


def test_continue_refuses_an_unknown_set_or_a_changed_lock(
    tmp_settings: Settings, tmp_path: Path, metrics: Metrics
) -> None:
    with pytest.raises(SetRefusedError):
        eval_a.run_set(tmp_settings, _opts(tmp_path, continue_id="nope"), overrides=_ov())
    folder = eval_a.run_set(tmp_settings, _opts(tmp_path, hours=0.0), overrides=_ov())
    metrics.lock[0] = "ef" * 32
    with pytest.raises(SetRefusedError):
        eval_a.run_set(tmp_settings, _opts(tmp_path, continue_id=folder.name), overrides=_ov())
    assert read_lines(folder) == [] and _cal_lines(folder) == []


# --- the model server ---


def _live(tmp_settings: Settings, base_url: str, server: str = "custom") -> Settings:
    env = {"FACTORY_MODEL_SERVER": server, "FACTORY_MODEL_LIGHT": "claude-haiku"}
    if base_url:
        env["FACTORY_MODEL_BASE_URL"] = base_url
    return dataclasses.replace(tmp_settings, mode="live", model_env=env)


def test_a_server_that_is_not_local_is_refused_without_a_spend_stop(
    tmp_settings: Settings, tmp_path: Path, metrics: Metrics
) -> None:
    live = _live(tmp_settings, "", server="openrouter")
    with pytest.raises(SetRefusedError):
        eval_a.run_set(live, _opts(tmp_path), overrides=_ov())
    assert not (tmp_settings.data_dir / "evals").exists()
    folder = eval_a.run_set(live, _opts(tmp_path, spend_stop=0.0), overrides=_ov())
    assert read_lines(folder) == [] and _cal_lines(folder) == []
    assert _json(folder / eval_a.SUMMARY_FILE)["stopped"] == "spend-stop"
    facts = _json(folder / eval_a.SET_FILE)
    assert facts["server"] == {"server": "openrouter", "local": False}
    assert facts["models"] == {"light": "claude-haiku"}


def test_a_local_server_needs_no_spend_stop_and_each_run_stores_it(
    tmp_settings: Settings, tmp_path: Path, metrics: Metrics
) -> None:
    live = _live(tmp_settings, "http://127.0.0.1:9/v1")
    folder = eval_a.run_set(live, _opts(tmp_path), overrides=_ov())
    lines = read_lines(folder)
    assert len(lines) == 6 and all(ln["error"] is None for ln in lines)
    assert _json(folder / eval_a.SET_FILE)["server"] == {"server": "custom", "local": True}
    assert "127.0.0.1" not in (folder / eval_a.SET_FILE).read_text()
    record = open_record(folder / "data" / "factory.sqlite")
    try:
        stored = record.model_server(lines[0]["run_id"])
    finally:
        record.close()
    assert stored is not None and stored["server"] == "custom"


def test_scripted_mode_without_test_models_is_refused(
    tmp_settings: Settings, tmp_path: Path, metrics: Metrics
) -> None:
    script = Script()
    for ov in (Overrides(models=script.models), Overrides(judge=script.judge)):
        with pytest.raises(SetRefusedError):
            eval_a.run_set(tmp_settings, _opts(tmp_path), overrides=ov)


# --- Jan's labels ---


def _full_set(tmp_settings: Settings, tmp_path: Path, script: Script | None = None) -> Path:
    eval_a.run_set(tmp_settings, _opts(tmp_path), overrides=_ov())
    return eval_a.run_set(tmp_settings, _opts(tmp_path, "full"), overrides=_ov(script))


def test_labels_writes_twenty_items_from_both_arms(
    tmp_settings: Settings, tmp_path: Path, metrics: Metrics
) -> None:
    folder = _full_set(tmp_settings, tmp_path)
    path = eval_a.write_labels_todo(tmp_settings, folder.name, tmp_path / "cases.json")
    assert path == folder / eval_a.LABELS_TODO_FILE
    todo = _json(path)
    assert len(todo) == eval_a_metrics.LABEL_SAMPLE == 20
    keys = [t["key"] for t in todo]
    assert len(set(keys)) == 20
    by_run = {ln["run_id"]: ln for ln in read_lines(folder)}
    assert {by_run[k.split(":")[0]]["arm"] for k in keys} == {"shape", "bare"}
    for t in todo:
        assert set(t) == {"key", "case", "item", "idea", "says", "correct", "wrong",
                          "output", "label"}  # fmt: skip
        assert t["label"] == "" and t["idea"] == IDEA and t["says"] == SAYS
        assert t["item"] != "i4"  # discovery items are not scored
        assert t["output"]["text"] == SPEC_TEXT
    # the same seed draws the same sample
    again = eval_a.write_labels_todo(tmp_settings, folder.name, tmp_path / "cases.json")
    assert [t["key"] for t in _json(again)] == keys


def test_report_reads_labels_json(tmp_settings: Settings, tmp_path: Path, metrics: Metrics) -> None:
    folder = _full_set(tmp_settings, tmp_path, Script(label="asked"))
    todo = _json(eval_a.write_labels_todo(tmp_settings, folder.name, tmp_path / "cases.json"))
    filled = [dict(t, label="correct") for t in todo[:5]] + [dict(todo[5], label="??")]
    (folder / eval_a.LABELS_FILE).write_text(json.dumps(filled))
    eval_a.report(tmp_settings, folder.name, tmp_path / "cases.json")
    call = metrics.summarize[-1]
    assert call["jan"] == {t["key"]: "correct" for t in todo[:5]}  # an unknown label is left out
    assert call["judged"] == {t["key"]: "asked" for t in todo[:5]}
    assert call["set_id"] == folder.name
    # a changed case set is refused
    metrics.lock[0] = "00" * 32
    with pytest.raises(SetRefusedError):
        eval_a.report(tmp_settings, folder.name, tmp_path / "cases.json")


# --- the CLI ---


@pytest.fixture
def cli_env(tmp_settings: Settings, monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> Path:
    monkeypatch.setenv("FACTORY_DATA_DIR", str(tmp_settings.data_dir))
    docs = tmp_path / "docs-evals"
    monkeypatch.setattr(cli, "EVAL_DOCS", docs)
    return docs


def test_cli_freeze(cli_env: Path, monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    seen: list[tuple[Path, Path]] = []

    def freeze(path: Path, rulebook_dir: Path) -> str:
        seen.append((path, rulebook_dir))
        return LOCK

    monkeypatch.setattr(eval_a_cases, "freeze", freeze)
    assert cli.main(["eval", "a", "freeze", "--cases", str(tmp_path / "c.json")]) == 0
    assert cli.main(["eval", "a", "freeze"]) == 0
    demo = eval_a.demo_rulebook()
    assert seen == [(tmp_path / "c.json", demo), (cli.EVAL_A_CASES, demo)]


def test_cli_smoke_and_run_publish_the_write_up(
    cli_env: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    got: list[SetOptions] = []

    def fake_run_set(settings: Settings, options: SetOptions, **kw: Any) -> Path:
        got.append(options)
        folder = eval_a.set_dir(settings, f"20261206-0100-{options.kind}-01234567")
        folder.mkdir(parents=True, exist_ok=True)
        (folder / eval_a.WRITE_UP_FILE).write_text("# write-up A\n")
        (folder / eval_a.SUMMARY_FILE).write_text(json.dumps({"stopped": None}))
        return folder

    monkeypatch.setattr(eval_a, "run_set", fake_run_set)
    assert cli.main(["eval", "a", "smoke"]) == 0
    assert got[0].kind == "smoke" and got[0].hours == eval_a.HOURS == 4.0
    assert got[0].spend_stop is None and got[0].judge_model == "gpt-6-luna"
    assert got[0].cases_path == cli.EVAL_A_CASES and got[0].change == "-"
    assert (cli_env / "A-20261206-0100-smoke-01234567.md").read_text() == "# write-up A\n"
    args = ["eval", "a", "run", "--repeats", "2", "--spend-stop", "1.5", "--change", "prompt v2",
            "--judge-model", "gpt-6.2-sol", "--hours", "2"]  # fmt: skip
    assert cli.main([*args, "--continue", "20261206-0100-full-01234567"]) == 0
    o = got[1]
    assert o.kind == "full" and o.repeats == 2 and o.spend_stop == 1.5 and o.hours == 2.0
    assert o.change == "prompt v2" and o.continue_id == "20261206-0100-full-01234567"
    assert o.judge_model == "gpt-6.2-sol"
    assert (cli_env / "A-20261206-0100-full-01234567.md").exists()
    assert cli.main(["eval", "a", "run", "--repeats", "0"]) == cli.EXIT_USAGE


def test_cli_refuses_a_server_that_is_not_local(
    cli_env: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.setenv("FACTORY_MODE", "live")
    monkeypatch.setenv("FACTORY_MODEL_SERVER", "openrouter")
    assert cli.main(["eval", "a", "smoke"]) == cli.EXIT_REFUSED
    assert "spend-stop" in capsys.readouterr().err


def test_cli_refuses_an_invalid_case_set(
    cli_env: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    def load(*a: Any, **kw: Any) -> Any:
        raise eval_a_cases.CasesError("a-01: idea")

    monkeypatch.setattr(eval_a_cases, "load", load)
    assert cli.main(["eval", "a", "report", "x"]) == cli.EXIT_REFUSED  # no such set
    monkeypatch.setattr(eval_a_cases, "freeze", load)
    assert cli.main(["eval", "a", "freeze"]) == cli.EXIT_REFUSED
    assert "a-01: idea" in capsys.readouterr().err


def test_cli_labels_and_report(
    cli_env: Path,
    tmp_settings: Settings,
    tmp_path: Path,
    metrics: Metrics,
    capsys: pytest.CaptureFixture[str],
) -> None:
    first = eval_a.run_set(tmp_settings, _opts(tmp_path), overrides=_ov())
    second = _full_set(tmp_settings, tmp_path)
    capsys.readouterr()
    cases = ["--cases", str(tmp_path / "cases.json")]
    assert cli.main(["eval", "a", "labels", second.name, *cases]) == 0
    assert len(_json(second / eval_a.LABELS_TODO_FILE)) == 20
    args = ["eval", "a", "report", second.name, "--previous", first.name, *cases]
    assert cli.main(args) == 0
    out = capsys.readouterr().out
    assert "| row shape |\n| row bare |" in out
    assert (cli_env / f"A-{second.name}.md").read_text() == "# A\n\nids and numbers only\n"
    rows = metrics.rows
    assert [r["arm"] for r in rows] == ["shape", "bare"]
    assert rows[0]["facts"]["set_id"] == second.name
    assert rows[0]["previous"]["set_id"] == first.name
    metrics.lock[0] = "00" * 32
    assert cli.main(args) == cli.EXIT_REFUSED


def test_the_sentinels_are_in_the_case() -> None:
    """The no-text test above means something: the case does carry the texts."""
    case = all_cases()[0]
    assert case.idea == IDEA and case.note == NOTE and case.items[0].says == SAYS
