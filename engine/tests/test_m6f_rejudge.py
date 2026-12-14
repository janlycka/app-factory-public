"""M6f J1 and J2: re-judging an evaluation A set with another judge (ADR-012, section
"Re-judging (M6f)").

J1: `eval_a.rejudge_set` scores the stored Shape outputs of a source set with another
judge in a set folder of its own (`<YYYYMMDD-HHMM>-rejudge-<lock8>`), calibration first,
one judge call per measured source line, the source's `case`, `arm`, `repeat` and
`run_id` kept, no Shape call and no Shape record run; the refusals. J2: Jan's labels for
the source set apply unchanged, the write-up line, and the regression row's reading.
Cases and metrics are faked (see `eval_a_fakes`) except in the J2 write-up and row tests,
which use the real `eval_a_metrics` functions.
"""

import dataclasses
import json
from pathlib import Path
from typing import Any

import pytest

from app_factory import cli, eval_a, eval_a_metrics
from app_factory.config import Settings
from app_factory.eval_a import Overrides, RejudgeOptions, SetOptions, SetRefusedError
from app_factory.eval_a_metrics import CALIBRATION_KEYS, RUN_KEYS
from app_factory.eval_c import read_lines
from app_factory.record import open_record
from eval_a_fakes import (
    LOCK,
    SPEC_TEXT,
    Metrics,
    Script,
    all_cases,
    calibration_outputs,
    human_text,
    install,
)

CALIBRATION_LINES = 2 * eval_a.CALIBRATION_REPEATS


@pytest.fixture
def metrics(monkeypatch: pytest.MonkeyPatch) -> Metrics:
    return install(monkeypatch, all_cases(), calibration_outputs())


class Clock:
    def __init__(self) -> None:
        self.t = 0.0

    def __call__(self) -> float:
        return self.t


def _json(path: Path) -> Any:
    return json.loads(path.read_text(encoding="utf-8"))


def _source(tmp_settings: Settings, tmp_path: Path, script: Script | None = None) -> Path:
    """A smoke set on the scripted model: the source of a re-judge."""
    script = script or Script()
    ov = Overrides(models=script.models, judge=script.judge, clock=Clock())
    opts = SetOptions(kind="smoke", cases_path=tmp_path / "cases.json")
    return eval_a.run_set(tmp_settings, opts, overrides=ov)


def _opts(tmp_path: Path, source: str, **kw: Any) -> RejudgeOptions:
    return RejudgeOptions(
        source_set=source, judge_model=kw.pop("judge_model", "gpt-6.2-sol"),
        cases_path=tmp_path / "cases.json", **kw,
    )  # fmt: skip


def _rejudge(tmp_settings: Settings, tmp_path: Path, source: Path, judge: Script) -> Path:
    # Shape on the re-judge's provider would fail every call: none may happen
    shape_fails = Script(fail=("shape",))
    ov = Overrides(models=shape_fails.models, judge=judge.judge, clock=Clock())
    return eval_a.rejudge_set(tmp_settings, _opts(tmp_path, source.name), overrides=ov)


# --- J1 ---


def test_a_rejudge_set_scores_the_stored_outputs_with_the_new_judge(
    tmp_settings: Settings, tmp_path: Path, metrics: Metrics
) -> None:
    source = _source(tmp_settings, tmp_path)  # the source's judge says `correct`
    src_lines = read_lines(source)
    judge = Script(label="wrong")
    folder = _rejudge(tmp_settings, tmp_path, source, judge)
    # its own folder, beside the source
    assert folder.parent == source.parent and folder != source
    assert folder.name.endswith(f"-rejudge-{LOCK[:8]}")
    facts = _json(folder / eval_a.SET_FILE)
    assert facts["kind"] == "rejudge" and facts["source_set"] == source.name
    assert facts["judge_model"] == "gpt-6.2-sol" and facts["set_id"] == folder.name
    assert set(eval_a_metrics.FACT_KEYS) <= set(facts)
    assert facts["lock"] == LOCK and facts["cases"] == _json(source / eval_a.SET_FILE)["cases"]
    # calibration with the new judge first, then one judge call per source line
    cal = [json.loads(x) for x in (folder / eval_a.CALIBRATION_FILE).read_text().splitlines()]
    assert len(cal) == CALIBRATION_LINES
    assert all(tuple(ln) == CALIBRATION_KEYS and ln["error"] is None for ln in cal)
    assert all(ln["labels"] == {"i1": "wrong", "i2": "wrong", "i3": "wrong"} for ln in cal)
    assert len(judge.judge.calls) == CALIBRATION_LINES + len(src_lines)
    # the judge sees the stored output (its text), as in the source set
    assert SPEC_TEXT in human_text(judge.judge.calls[CALIBRATION_LINES])
    lines = read_lines(folder)
    assert [(ln["case"], ln["arm"], ln["repeat"], ln["run_id"]) for ln in lines] == [
        (s["case"], s["arm"], s["repeat"], s["run_id"]) for s in src_lines
    ]
    for ln, src in zip(lines, src_lines, strict=True):
        assert tuple(ln) == RUN_KEYS
        assert ln["set_id"] == folder.name and ln["kind"] == "rejudge"
        assert ln["error"] is None and ln["error_kind"] is None
        assert ln["labels"] == {"i1": "wrong", "i2": "wrong", "i3": "wrong"}
        assert src["labels"] == {"i1": "correct", "i2": "correct", "i3": "correct"}
        assert ln["questions"] == ["i2"]
        assert ln["overrides"] == src["overrides"] and ln["held"] == src["held"]
        assert ln["shape_calls"] == 0 and ln["judge_calls"] == 1
        assert ln["input_tokens"] == 0 and ln["output_tokens"] == 0
        saved = _json(folder / "data" / "outputs" / f"{ln['run_id']}.json")
        stored = _json(source / "data" / "outputs" / f"{ln['run_id']}.json")
        assert saved["output"] == stored["output"]
        assert {i["label"] for i in saved["judge"]["items"]} == {"wrong"}
        assert all(len(i["quote"]) <= eval_a.QUOTE_MAX for i in saved["judge"]["items"])
    # no Shape call, no Shape record run: every booked call of the set is the judge's
    record = open_record(folder / "data" / "factory.sqlite")
    try:
        calls = [c for r in record.runs() for c in record.model_calls(r.run_id)]
    finally:
        record.close()
    assert calls and {c["role"] for c in calls} == {"judge"}
    assert len(calls) == CALIBRATION_LINES + len(src_lines)
    # the source set is untouched
    assert read_lines(source) == src_lines
    summary = _json(folder / eval_a.SUMMARY_FILE)
    assert summary["kind"] == "rejudge" and summary["stopped"] is None


def test_a_source_line_without_a_stored_output_becomes_a_harness_error(
    tmp_settings: Settings, tmp_path: Path, metrics: Metrics
) -> None:
    source = _source(tmp_settings, tmp_path)
    src_lines = read_lines(source)
    gone = src_lines[1]["run_id"]
    (source / "data" / "outputs" / f"{gone}.json").unlink()
    judge = Script()
    folder = _rejudge(tmp_settings, tmp_path, source, judge)
    lines = read_lines(folder)
    assert len(lines) == len(src_lines)
    bad = [ln for ln in lines if ln["error_kind"] is not None]
    assert len(bad) == 1
    assert bad[0]["run_id"] == gone and bad[0]["error_kind"] == "harness"
    assert bad[0]["error"] == eval_a.NO_STORED_OUTPUT
    assert bad[0]["labels"] == {} and bad[0]["judge_calls"] == 0
    assert len(judge.judge.calls) == CALIBRATION_LINES + len(src_lines) - 1


def test_a_source_harness_error_is_not_judged(
    tmp_settings: Settings, tmp_path: Path, metrics: Metrics
) -> None:
    source = _source(tmp_settings, tmp_path, Script(fail_bare=True))
    measured = [ln for ln in read_lines(source) if ln["error_kind"] is None]
    assert 0 < len(measured) < len(read_lines(source))
    folder = _rejudge(tmp_settings, tmp_path, source, Script())
    assert [ln["run_id"] for ln in read_lines(folder)] == [ln["run_id"] for ln in measured]


def test_a_judge_error_is_a_harness_error_and_three_in_a_row_stop(
    tmp_settings: Settings, tmp_path: Path, metrics: Metrics
) -> None:
    source = _source(tmp_settings, tmp_path)
    folder = _rejudge(tmp_settings, tmp_path, source, Script(fail=("judge",)))
    # the calibration's three errors in a row stop the set before any line
    assert _json(folder / eval_a.SUMMARY_FILE)["stopped"] == "harness-errors"
    assert read_lines(folder) == []


def test_refusals(
    tmp_settings: Settings, tmp_path: Path, metrics: Metrics, monkeypatch: pytest.MonkeyPatch
) -> None:
    source = _source(tmp_settings, tmp_path)
    script = Script()
    ov = Overrides(judge=script.judge, clock=Clock())
    before = sorted(p.name for p in source.parent.iterdir())

    def refused(settings: Settings, opts: RejudgeOptions) -> None:
        with pytest.raises(SetRefusedError):
            eval_a.rejudge_set(settings, opts, overrides=ov)
        assert sorted(p.name for p in source.parent.iterdir()) == before

    # a missing source set
    refused(tmp_settings, _opts(tmp_path, "20990101-0000-smoke-deadbeef"))
    # the cases lock differs from the case file's
    metrics.lock[0] = "00" * 32
    refused(tmp_settings, _opts(tmp_path, source.name))
    metrics.lock[0] = LOCK
    # a judge of the light model's family (the source's stored light model)
    facts_path = source / eval_a.SET_FILE
    facts = _json(facts_path)
    facts_path.write_text(json.dumps(dict(facts, models={"light": "gpt-5-mini"})))
    refused(tmp_settings, _opts(tmp_path, source.name))
    facts_path.write_text(json.dumps(facts))
    # a server that is not local, without a spend stop
    env = {"FACTORY_MODEL_SERVER": "openrouter", "FACTORY_MODEL_LIGHT": "claude-haiku"}
    live = dataclasses.replace(tmp_settings, mode="live", model_env=env)
    refused(live, _opts(tmp_path, source.name))
    # scripted mode without a test judge
    with pytest.raises(SetRefusedError):
        eval_a.rejudge_set(tmp_settings, _opts(tmp_path, source.name))
    # with a spend stop the set starts (and stops at once: 0.0 is reached)
    folder = eval_a.rejudge_set(live, _opts(tmp_path, source.name, spend_stop=0.0), overrides=ov)
    assert _json(folder / eval_a.SUMMARY_FILE)["stopped"] == "spend-stop"
    # a re-judge set is not a source: its outputs are another set's
    with pytest.raises(SetRefusedError):
        eval_a.rejudge_set(tmp_settings, _opts(tmp_path, folder.name), overrides=ov)


def test_a_local_live_server_judge_from_another_family_runs(
    tmp_settings: Settings, tmp_path: Path, metrics: Metrics
) -> None:
    env = {"FACTORY_MODEL_SERVER": "custom", "FACTORY_MODEL_LIGHT": "claude-haiku",
           "FACTORY_MODEL_BASE_URL": "http://127.0.0.1:9/v1"}  # fmt: skip
    live = dataclasses.replace(tmp_settings, mode="live", model_env=env)
    script = Script()
    src = eval_a.run_set(
        live, SetOptions(kind="smoke", cases_path=tmp_path / "cases.json"),
        overrides=Overrides(models=script.models, judge=script.judge, clock=Clock()),
    )  # fmt: skip
    folder = eval_a.rejudge_set(
        live, _opts(tmp_path, src.name), overrides=Overrides(judge=Script().judge, clock=Clock())
    )
    facts = _json(folder / eval_a.SET_FILE)
    assert facts["models"] == {"light": "claude-haiku"}  # the judged model: the source's
    assert facts["server"] == {"server": "custom", "local": True}
    assert len(read_lines(folder)) == len(read_lines(src))
    # the same family as the stored light model is refused
    with pytest.raises(SetRefusedError):
        eval_a.rejudge_set(
            live, _opts(tmp_path, src.name, judge_model="claude-sonnet"),
            overrides=Overrides(judge=Script().judge, clock=Clock()),
        )  # fmt: skip


# --- J2 ---


def _labels(folder: Path, keys: list[str], label: str) -> None:
    data = [{"key": k, "label": label} for k in keys]
    (folder / eval_a.LABELS_FILE).write_text(json.dumps(data))


def test_report_on_a_rejudge_set_reads_the_source_sets_labels(
    tmp_settings: Settings, tmp_path: Path, metrics: Metrics
) -> None:
    source = _source(tmp_settings, tmp_path)
    folder = _rejudge(tmp_settings, tmp_path, source, Script(label="wrong"))
    keys = [f"{ln['run_id']}:i1" for ln in read_lines(source)][:3]
    _labels(source, keys, "correct")
    eval_a.report(tmp_settings, source.name, tmp_path / "cases.json")
    assert metrics.summarize[-1]["judged"] == dict.fromkeys(keys, "correct")
    eval_a.report(tmp_settings, folder.name, tmp_path / "cases.json")
    call = metrics.summarize[-1]
    assert call["set_id"] == folder.name
    assert call["jan"] == dict.fromkeys(keys, "correct")  # the same keys apply unchanged
    assert call["judged"] == dict.fromkeys(keys, "wrong")  # the new judge's labels
    # a labels.json of its own wins
    _labels(folder, keys[:1], "missed")
    eval_a.report(tmp_settings, folder.name, tmp_path / "cases.json")
    assert metrics.summarize[-1]["jan"] == {keys[0]: "missed"}
    # labels-todo on a re-judge set draws the same keys' shape (its outputs are stored)
    todo = _json(eval_a.write_labels_todo(tmp_settings, folder.name, tmp_path / "cases.json"))
    assert todo and all(t["output"]["text"] for t in todo)


def _rejudge_facts() -> dict[str, Any]:
    return {
        "set_id": "20261206-1200-rejudge-abababab", "kind": "rejudge",
        "source_set": "20261205-1739-full-abababab", "lock": LOCK,
        "judge_model": "gpt-6.2-sol", "models": {"light": "claude-haiku"},
        "started_at": "2026-12-06T12:00:00Z", "rulebook": "demo @ 01234567",
        "prompt_hash": {"shape": "a" * 64, "bare": "b" * 64},
    }  # fmt: skip


def _summary(pass_rate: float, verdict: str) -> dict[str, Any]:
    labels = list(eval_a_metrics.LABELS)
    usable = {
        "usable": True, "agreement": 1.0, "usable_labels": labels,
        "by_label": dict.fromkeys(labels, 1.0), "asks_agreement": 1.0,
    }  # fmt: skip
    return {
        "set_id": "x", "kind": "full", "arms": ["shape", "bare"],
        "aggregates": {a: {"all": {"pass_rate": pass_rate}} for a in ("shape", "bare")},
        "cases": {"a-01": {a: {"verdict": verdict, "passes": 3 if verdict == "pass" else 0,
                               "runs": 3} for a in ("shape", "bare")}},
        "noise": {"shape": 0.0, "bare": 0.0}, "judge": usable,
    }  # fmt: skip


def test_the_write_up_says_only_the_judge_differs() -> None:
    facts = _rejudge_facts()
    text = eval_a_metrics.write_up(facts, _summary(0.5, "pass"))
    assert (
        "re-judged: Shape outputs from set 20261205-1739-full-abababab; only the judge differs"
        in text
    )
    plain = eval_a_metrics.write_up(dict(facts, kind="full"), _summary(0.5, "pass"))
    assert "re-judged" not in plain


def test_the_regression_row_reads_judge_change_never_a_shape_result() -> None:
    facts = _rejudge_facts()
    now, before = _summary(1.0, "pass"), _summary(0.0, "fail")
    for arm in eval_a_metrics.ARMS:
        row = eval_a_metrics.regression_row(facts, now, arm, before)
        cells = [c.strip() for c in row.strip("|").split("|")]
        reading = cells[eval_a_metrics.REGRESSION_COLUMNS.index("reading")]
        movement = cells[eval_a_metrics.REGRESSION_COLUMNS.index(
            "fixed / broken / unchanged / flaky")]  # fmt: skip
        assert "judge change" in reading
        assert "result" not in reading.replace("not a Shape result", "")
        assert "1 / 0" not in movement and "judge change" in movement
        # without a previous set, still a judge change, not a baseline
        row = eval_a_metrics.regression_row(facts, now, arm, None)
        assert "judge change" in row and "baseline" not in row
    # a Shape set keeps its comparison
    row = eval_a_metrics.regression_row(dict(facts, kind="full"), now, "shape", before)
    assert "result: pass rate +1.00" in row and "1 / 0 / 0 / 0" in row


# --- the CLI ---


def test_cli_rejudge(
    tmp_settings: Settings, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    monkeypatch.setenv("FACTORY_DATA_DIR", str(tmp_settings.data_dir))
    docs = tmp_path / "docs-evals"
    monkeypatch.setattr(cli, "EVAL_DOCS", docs)
    got: list[RejudgeOptions] = []

    def fake(settings: Settings, options: RejudgeOptions, **kw: Any) -> Path:
        got.append(options)
        folder = eval_a.set_dir(settings, "20261206-1200-rejudge-01234567")
        folder.mkdir(parents=True, exist_ok=True)
        (folder / eval_a.WRITE_UP_FILE).write_text("# re-judge\n")
        (folder / eval_a.SUMMARY_FILE).write_text(json.dumps({"stopped": None}))
        return folder

    monkeypatch.setattr(eval_a, "rejudge_set", fake)
    args = ["eval", "a", "rejudge", "20261205-1739-full-abababab", "--judge-model", "gpt-6.2-sol"]
    assert cli.main(args) == 0
    o = got[0]
    assert o.source_set == "20261205-1739-full-abababab" and o.judge_model == "gpt-6.2-sol"
    assert o.spend_stop is None and o.cases_path == cli.EVAL_A_CASES
    assert (docs / "A-20261206-1200-rejudge-01234567.md").read_text() == "# re-judge\n"
    more = ["--spend-stop", "0.5", "--cases", str(tmp_path / "c.json")]
    assert cli.main([*args, *more]) == 0
    assert got[1].spend_stop == 0.5 and got[1].cases_path == tmp_path / "c.json"
    # the judge model is required
    assert cli.main(args[:4]) == cli.EXIT_USAGE
