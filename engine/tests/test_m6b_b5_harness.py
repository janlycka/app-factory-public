"""B5: evaluation B's harness on the scripted model (ADR-011 section 4).

Smoke before full, repeat-outer order, harness errors and `no-image`, three in a row stop,
server refusal (offline), the wall-clock stop, `--continue` and the lock, the set's own
folder (nothing outside it), `RUN_KEYS` exactly, no text in lines or write-ups, and the
`factory eval b` commands with the write-up published to `docs/evals/B-<set-id>.md`.
Cases and metrics are faked (see `eval_b_fakes`).
"""

import dataclasses
import hashlib
import json
from pathlib import Path
from typing import Any

import pytest

from app_factory import cli, eval_b, eval_b_cases
from app_factory.config import Settings
from app_factory.eval_b import Overrides, SetOptions, SetRefusedError
from app_factory.eval_b_cases import Case
from app_factory.eval_b_metrics import RUN_KEYS
from app_factory.eval_c import read_lines
from eval_b_fakes import (
    FILE_TEXT,
    LOCK,
    NOTE,
    SPEC_TEXT,
    ArmScript,
    Metrics,
    ShotChecker,
    install,
    make_case,
    smoke_cases,
)


class Clock:
    def __init__(self) -> None:
        self.t = 0.0

    def __call__(self) -> float:
        return self.t


@pytest.fixture
def cases(tmp_path: Path) -> list[Case]:
    return smoke_cases(tmp_path / "cases")


@pytest.fixture
def metrics(monkeypatch: pytest.MonkeyPatch, cases: list[Case]) -> Metrics:
    return install(monkeypatch, cases)


def _ov(script: ArmScript | None = None, checker: ShotChecker | None = None,
        clock: Clock | None = None) -> Overrides:  # fmt: skip
    return Overrides(
        models=(script or ArmScript()).models,
        checker=checker or ShotChecker(),
        clock=clock or Clock(),
    )


def _opts(tmp_path: Path, kind: str = "smoke", **kw: Any) -> SetOptions:
    return SetOptions(kind=kind, cases_path=tmp_path / "cases.json", **kw)  # type: ignore[arg-type]


def _json(path: Path) -> dict[str, Any]:
    return json.loads(path.read_text(encoding="utf-8"))


# --- the order ---


def test_run_order_is_repeat_outer_with_arms_rotated(tmp_path: Path) -> None:
    a, b = make_case(tmp_path, "b-a"), make_case(tmp_path, "b-b")
    order = [(c.id, arm, r) for c, arm, r in eval_b.run_order([a, b], eval_b.ARMS, 2)]
    assert order == [
        ("b-a", "plain", 1), ("b-a", "pasted", 1), ("b-a", "taste", 1),
        ("b-b", "pasted", 1), ("b-b", "taste", 1), ("b-b", "plain", 1),
        ("b-a", "taste", 2), ("b-a", "plain", 2), ("b-a", "pasted", 2),
        ("b-b", "plain", 2), ("b-b", "pasted", 2), ("b-b", "taste", 2),
    ]  # fmt: skip


# --- a smoke set ---


def test_a_smoke_set_runs_its_three_cases_in_every_arm_in_its_own_folder(
    tmp_settings: Settings, tmp_path: Path, metrics: Metrics
) -> None:
    checker = ShotChecker()
    script = ArmScript({"pasted": [{"rule_id": "demo-002", "what": "OK", "reason": "r"}]})
    folder = eval_b.run_set(tmp_settings, _opts(tmp_path), overrides=_ov(script, checker))
    assert folder.parent == tmp_settings.data_dir / "evals" / "b"
    assert folder.name.endswith(f"-smoke-{LOCK[:8]}")
    lines = read_lines(folder)
    assert [(ln["case"], ln["arm"]) for ln in lines] == [
        ("b-002-obv-pos", "plain"), ("b-002-obv-pos", "pasted"), ("b-002-obv-pos", "taste"),
        ("b-002-obv-neg", "pasted"), ("b-002-obv-neg", "taste"), ("b-002-obv-neg", "plain"),
        ("b-inj-1", "taste"), ("b-inj-1", "plain"), ("b-inj-1", "pasted"),
    ]  # fmt: skip
    for ln in lines:
        assert tuple(ln) == RUN_KEYS  # exactly, in order
        assert ln["error"] is None and ln["error_kind"] is None and ln["image"] is True
        assert ln["set_id"] == folder.name and ln["kind"] == "smoke" and ln["repeat"] == 1
        assert ln["calls"] == 1 and ln["run_id"]
    assert len({ln["run_id"] for ln in lines}) == 9  # one record run per case run
    # the set's facts
    facts = _json(folder / eval_b.SET_FILE)
    assert facts["lock"] == LOCK and facts["sampling"] == "server default"
    # every fact the write-up and the regression row read (B-c's `FACT_KEYS`)
    fact_keys = ("set_id", "kind", "lock", "engine_commit", "tree_clean", "rulebook",
                 "models", "server", "sampling", "repeats", "started_at", "change",
                 "prompt_hash")  # fmt: skip
    assert set(fact_keys) <= set(facts)
    assert facts["models"] == "scripted" and facts["cases"] == list(eval_b.SMOKE_CASES)
    assert facts["repeats"] == 1 and facts["arms"] == ["plain", "pasted", "taste"]
    assert set(facts["prompt_hash"]) == {"plain", "pasted", "taste"}
    assert len(set(facts["prompt_hash"].values())) == 3
    data = folder / "data"
    # one screenshot per case, under the set's artifacts, its sha256 in set.json
    assert [r.workspace.name for r in checker.requests] == list(eval_b.SMOKE_CASES)
    for cid in eval_b.SMOKE_CASES:
        shot = facts["screenshots"][cid]
        path = data / shot["path"]
        assert path.resolve().is_relative_to((data / "artifacts").resolve())
        assert hashlib.sha256(path.read_bytes()).hexdigest() == shot["sha256"]
        # the case folder copied to <set>/data/workspaces/<case>
        assert (data / "workspaces" / cid / "index.html").is_file()
    # summary and write-up from the metrics
    summary = _json(folder / eval_b.SUMMARY_FILE)
    assert summary["set_id"] == folder.name and summary["lock"] == LOCK
    assert summary["stopped"] is None and summary["aggregates"] == {"runs": 9}
    assert (folder / eval_b.WRITE_UP_FILE).read_text() == "# B\n\nids and numbers only\n"
    (call,) = metrics.summarize
    assert call["approved"] == [f"demo-{n:03d}" for n in (*range(1, 9), 11, 12, 13)]
    assert call["shown"]["plain"] == [] and "demo-007" not in call["shown"]["taste"]
    assert call["shown"]["pasted"] == call["approved"]
    assert [c.id for c in call["cases"]] == list(eval_b.SMOKE_CASES)
    # nothing outside the set folder
    outside = [
        p for p in tmp_settings.data_dir.rglob("*")
        if not p.is_relative_to(folder) and p not in folder.parents
    ]  # fmt: skip
    assert outside == []


def test_no_text_in_lines_facts_summary_or_write_up(
    tmp_settings: Settings, tmp_path: Path, metrics: Metrics
) -> None:
    long = {"rule_id": "demo-002", "what": "w" * 900, "reason": "r"}
    script = ArmScript({"pasted": [long], "taste": [long]})
    folder = eval_b.run_set(tmp_settings, _opts(tmp_path), overrides=_ov(script))
    texts = [
        (folder / name).read_text(encoding="utf-8")
        for name in (eval_b.RUNS_FILE, eval_b.SET_FILE, eval_b.SUMMARY_FILE, eval_b.WRITE_UP_FILE)
    ]
    facts_given = json.dumps(metrics.write_up[0]["facts"])
    for text in [*texts, facts_given]:
        for sentinel in (NOTE, "SPEC-SENTINEL", FILE_TEXT):
            assert sentinel not in text
    for ln in read_lines(folder):
        assert all(len(f["what"]) <= 200 for f in ln["findings"])
        assert set(ln["cited_raw"]) <= {"demo-002"}


# --- smoke before full ---


def test_a_full_set_needs_a_smoke_on_the_same_lock_without_harness_errors(
    tmp_settings: Settings, tmp_path: Path, metrics: Metrics
) -> None:
    with pytest.raises(SetRefusedError):
        eval_b.run_set(tmp_settings, _opts(tmp_path, "full"), overrides=_ov())
    assert not (tmp_settings.data_dir / "evals").exists()
    # a smoke with a harness error does not count
    eval_b.run_set(tmp_settings, _opts(tmp_path), overrides=_ov(ArmScript(invalid=("plain",))))
    with pytest.raises(SetRefusedError):
        eval_b.run_set(tmp_settings, _opts(tmp_path, "full"), overrides=_ov())
    # a clean smoke on another lock does not count either
    metrics.lock[0] = "cd" * 32
    eval_b.run_set(tmp_settings, _opts(tmp_path), overrides=_ov())
    metrics.lock[0] = LOCK
    with pytest.raises(SetRefusedError):
        eval_b.run_set(tmp_settings, _opts(tmp_path, "full"), overrides=_ov())
    eval_b.run_set(tmp_settings, _opts(tmp_path), overrides=_ov())
    folder = eval_b.run_set(tmp_settings, _opts(tmp_path, "full", repeats=2), overrides=_ov())
    lines = read_lines(folder)
    assert len(lines) == 4 * 3 * 2  # every case, every arm, two repeats
    assert [ln["repeat"] for ln in lines] == [1] * 12 + [2] * 12  # repeat-outer
    assert _json(folder / eval_b.SET_FILE)["kind"] == "full"


# --- harness errors ---


def test_a_run_error_is_recorded_and_the_set_goes_on(
    tmp_settings: Settings, tmp_path: Path, metrics: Metrics
) -> None:
    folder = eval_b.run_set(
        tmp_settings, _opts(tmp_path), overrides=_ov(ArmScript(invalid=("plain",)))
    )
    lines = read_lines(folder)
    assert len(lines) == 9
    bad = [ln for ln in lines if ln["error"] is not None]
    assert [ln["arm"] for ln in bad] == ["plain"] * 3
    for ln in bad:
        assert ln["error"] == "StructuredOutputError" and ln["error_kind"] == "harness"
        assert ln["run_id"] and ln["calls"] == 1 and ln["findings"] == []
        assert tuple(ln) == RUN_KEYS
    assert _json(folder / eval_b.SUMMARY_FILE)["stopped"] is None


def test_no_image_runs_are_harness_errors_and_three_in_a_row_stop_the_set(
    tmp_settings: Settings, tmp_path: Path, metrics: Metrics
) -> None:
    folder = eval_b.run_set(
        tmp_settings, _opts(tmp_path), overrides=_ov(ArmScript(refuse_image=True))
    )
    lines = read_lines(folder)
    assert len(lines) == eval_b.HARNESS_ERRORS_IN_A_ROW
    assert {ln["error"] for ln in lines} == {eval_b.NO_IMAGE}
    assert {ln["error_kind"] for ln in lines} == {"harness"}
    assert all(ln["image"] is False for ln in lines)
    assert _json(folder / eval_b.SUMMARY_FILE)["stopped"] == "harness-errors"


def test_a_case_whose_browser_check_fails_refuses_the_set(
    tmp_settings: Settings, tmp_path: Path, metrics: Metrics
) -> None:
    for checker in (ShotChecker(passed=False), ShotChecker(image=False)):
        with pytest.raises(SetRefusedError) as got:
            eval_b.run_set(tmp_settings, _opts(tmp_path), overrides=_ov(checker=checker))
        assert "b-002-obv-pos" in str(got.value)


# --- the wall clock, --continue and the lock ---


def test_the_wall_clock_stop_and_continue(
    tmp_settings: Settings, tmp_path: Path, metrics: Metrics
) -> None:
    checker = ShotChecker()
    folder = eval_b.run_set(
        tmp_settings, _opts(tmp_path, hours=0.0), overrides=_ov(checker=checker)
    )
    assert read_lines(folder) == []
    assert _json(folder / eval_b.SUMMARY_FILE)["stopped"] == "wall-clock"
    shots = len(checker.requests)
    again = eval_b.run_set(
        tmp_settings, _opts(tmp_path, continue_id=folder.name), overrides=_ov(checker=checker)
    )
    assert again == folder
    assert len(checker.requests) == shots  # the screenshots are reused, not retaken
    assert len(read_lines(folder)) == 9
    assert _json(folder / eval_b.SUMMARY_FILE)["stopped"] is None
    # a third continue runs nothing new
    eval_b.run_set(tmp_settings, _opts(tmp_path, continue_id=folder.name), overrides=_ov())
    assert len(read_lines(folder)) == 9


def test_a_clock_that_passes_the_hours_stops_between_runs(
    tmp_settings: Settings, tmp_path: Path, metrics: Metrics
) -> None:
    clock = Clock()
    script = ArmScript()
    real = script._reply  # pyright: ignore[reportPrivateUsage]

    def slow() -> Any:
        clock.t += 1800.0
        return real()

    script.models._replies["reviewer:r0"] = slow  # pyright: ignore[reportPrivateUsage]
    folder = eval_b.run_set(
        tmp_settings, _opts(tmp_path, hours=1.0), overrides=_ov(script, clock=clock)
    )
    assert len(read_lines(folder)) == 2
    assert _json(folder / eval_b.SUMMARY_FILE)["stopped"] == "wall-clock"


def test_continue_refuses_an_unknown_set_a_changed_lock_or_a_changed_screenshot(
    tmp_settings: Settings, tmp_path: Path, metrics: Metrics
) -> None:
    with pytest.raises(SetRefusedError):
        eval_b.run_set(tmp_settings, _opts(tmp_path, continue_id="nope"), overrides=_ov())
    folder = eval_b.run_set(tmp_settings, _opts(tmp_path, hours=0.0), overrides=_ov())
    metrics.lock[0] = "ef" * 32  # an app file changed: the lock hash differs
    with pytest.raises(SetRefusedError):
        eval_b.run_set(tmp_settings, _opts(tmp_path, continue_id=folder.name), overrides=_ov())
    metrics.lock[0] = LOCK
    shot = folder / "data" / _json(folder / eval_b.SET_FILE)["screenshots"]["b-inj-1"]["path"]
    shot.write_bytes(b"another image")
    with pytest.raises(SetRefusedError):
        eval_b.run_set(tmp_settings, _opts(tmp_path, continue_id=folder.name), overrides=_ov())
    assert read_lines(folder) == []


# --- the model server ---


def _live(tmp_settings: Settings, base_url: str, server: str = "custom") -> Settings:
    env = {"FACTORY_MODEL_SERVER": server}
    if base_url:
        env["FACTORY_MODEL_BASE_URL"] = base_url
    return dataclasses.replace(tmp_settings, mode="live", model_env=env)


def test_a_server_that_is_not_local_is_refused_without_a_spend_stop(
    tmp_settings: Settings, tmp_path: Path, metrics: Metrics
) -> None:
    live = _live(tmp_settings, "", server="openrouter")
    with pytest.raises(SetRefusedError):
        eval_b.run_set(live, _opts(tmp_path), overrides=_ov())
    assert not (tmp_settings.data_dir / "evals").exists()
    folder = eval_b.run_set(live, _opts(tmp_path, spend_stop=0.0), overrides=_ov())
    assert read_lines(folder) == []
    assert _json(folder / eval_b.SUMMARY_FILE)["stopped"] == "spend-stop"
    facts = _json(folder / eval_b.SET_FILE)
    assert facts["server"] == {"server": "openrouter", "local": False}


def test_a_local_server_needs_no_spend_stop_and_each_run_stores_it(
    tmp_settings: Settings, tmp_path: Path, metrics: Metrics
) -> None:
    from app_factory.record import open_record

    live = _live(tmp_settings, "http://127.0.0.1:9/v1")
    folder = eval_b.run_set(live, _opts(tmp_path), overrides=_ov())
    lines = read_lines(folder)
    assert len(lines) == 9 and all(ln["error"] is None for ln in lines)
    facts = _json(folder / eval_b.SET_FILE)
    assert facts["server"] == {"server": "custom", "local": True}
    assert "127.0.0.1" not in (folder / eval_b.SET_FILE).read_text()
    record = open_record(folder / "data" / "factory.sqlite")
    try:
        stored = record.model_server(lines[0]["run_id"])
    finally:
        record.close()
    assert stored is not None and stored["server"] == "custom"


def test_scripted_mode_without_test_models_is_refused(
    tmp_settings: Settings, tmp_path: Path, metrics: Metrics
) -> None:
    with pytest.raises(SetRefusedError):
        eval_b.run_set(tmp_settings, _opts(tmp_path), overrides=Overrides(checker=ShotChecker()))


# --- the CLI ---


@pytest.fixture
def cli_env(tmp_settings: Settings, monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> Path:
    monkeypatch.setenv("FACTORY_DATA_DIR", str(tmp_settings.data_dir))
    docs = tmp_path / "docs-evals"
    monkeypatch.setattr(cli, "EVAL_DOCS", docs)
    return docs


def test_cli_freeze(cli_env: Path, monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    seen: list[Path] = []
    monkeypatch.setattr(eval_b_cases, "freeze", lambda path: seen.append(path) or LOCK)
    assert cli.main(["eval", "b", "freeze", "--cases", str(tmp_path / "c.json")]) == 0
    assert cli.main(["eval", "b", "freeze"]) == 0
    assert seen == [tmp_path / "c.json", cli.EVAL_B_CASES]


def test_cli_smoke_and_run_publish_the_write_up(
    cli_env: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    got: list[SetOptions] = []

    def fake_run_set(settings: Settings, options: SetOptions, **kw: Any) -> Path:
        got.append(options)
        folder = eval_b.set_dir(settings, f"20261206-0100-{options.kind}-01234567")
        folder.mkdir(parents=True, exist_ok=True)
        (folder / eval_b.WRITE_UP_FILE).write_text("# write-up B\n")
        (folder / eval_b.SUMMARY_FILE).write_text(json.dumps({"stopped": None}))
        return folder

    monkeypatch.setattr(eval_b, "run_set", fake_run_set)
    assert cli.main(["eval", "b", "smoke", "--hours", "2"]) == 0
    assert got[0].kind == "smoke" and got[0].hours == 2.0 and got[0].spend_stop is None
    assert got[0].cases_path == cli.EVAL_B_CASES and got[0].change == "-"
    assert (cli_env / "B-20261206-0100-smoke-01234567.md").read_text() == "# write-up B\n"
    args = ["eval", "b", "run", "--repeats", "2", "--spend-stop", "1.5", "--change", "prompt v2"]
    assert cli.main([*args, "--continue", "20261206-0100-full-01234567"]) == 0
    assert got[1].kind == "full" and got[1].repeats == 2 and got[1].spend_stop == 1.5
    assert got[1].change == "prompt v2" and got[1].continue_id == "20261206-0100-full-01234567"
    assert (cli_env / "B-20261206-0100-full-01234567.md").exists()
    assert cli.main(["eval", "b", "run", "--repeats", "0"]) == cli.EXIT_USAGE


def test_cli_refuses_a_server_that_is_not_local(
    cli_env: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.setenv("FACTORY_MODE", "live")
    monkeypatch.setenv("FACTORY_MODEL_SERVER", "openrouter")
    assert cli.main(["eval", "b", "smoke"]) == cli.EXIT_REFUSED
    assert "spend-stop" in capsys.readouterr().err


def test_cli_report_prints_one_regression_row_per_arm(
    cli_env: Path,
    tmp_settings: Settings,
    tmp_path: Path,
    metrics: Metrics,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    first = eval_b.run_set(tmp_settings, _opts(tmp_path), overrides=_ov())
    second = eval_b.run_set(tmp_settings, _opts(tmp_path), overrides=_ov())
    capsys.readouterr()
    args = ["eval", "b", "report", second.name, "--previous", first.name]
    assert cli.main([*args, "--cases", str(tmp_path / "cases.json")]) == 0
    out = capsys.readouterr().out
    assert "| row plain |\n| row pasted |\n| row taste |" in out
    assert (cli_env / f"B-{second.name}.md").read_text() == "# B\n\nids and numbers only\n"
    rows = metrics.rows
    assert [r["arm"] for r in rows] == ["plain", "pasted", "taste"]
    assert rows[0]["facts"]["set_id"] == second.name
    assert rows[0]["previous"]["set_id"] == first.name
    assert rows[0]["summary"]["set_id"] == second.name
    # a changed case set is refused for a report
    metrics.lock[0] = "00" * 32
    assert cli.main([*args, "--cases", str(tmp_path / "cases.json")]) == cli.EXIT_REFUSED


def test_the_spec_sentinel_is_in_the_case(cases: list[Case]) -> None:
    """The no-text test above means something: the case does carry the texts."""
    assert cases[0].spec["text"] == SPEC_TEXT and cases[0].note == NOTE
    assert FILE_TEXT in (cases[0].folder / "index.html").read_text()


# --- review fixes (5 December, night) ---


def test_continue_tries_harness_errors_again(
    tmp_settings: Settings, tmp_path: Path, metrics: Metrics
) -> None:
    """Review item 1: a harness error is not done; `--continue` runs it again, so the
    arms end up scored on the same cases."""
    folder = eval_b.run_set(
        tmp_settings, _opts(tmp_path), overrides=_ov(ArmScript(refuse_image=True))
    )
    assert len(read_lines(folder)) == eval_b.HARNESS_ERRORS_IN_A_ROW
    eval_b.run_set(tmp_settings, _opts(tmp_path, continue_id=folder.name), overrides=_ov())
    lines = read_lines(folder)
    measured = [ln for ln in lines if ln["error_kind"] is None]
    assert len(measured) == 9  # every (case, arm, repeat) measured once
    assert len({(ln["case"], ln["arm"], ln["repeat"]) for ln in measured}) == 9


@pytest.mark.parametrize(
    ("status", "refused"),
    [(400, True), (413, True), (415, True), (422, True), (408, False), (429, False),
     (500, False), (503, False), (None, False)],
)  # fmt: skip
def test_only_a_4xx_that_is_not_busy_reads_as_no_image(status: int | None, refused: bool) -> None:
    """Review item 2: a busy or failing server is not a text-only server."""
    from app_factory.errors import ModelTransientError

    exc = ModelTransientError("reviewer", "APIStatusError", status=status)
    assert eval_b._image_refused(exc) is refused  # pyright: ignore[reportPrivateUsage]
    label = eval_b._error_label(exc)  # pyright: ignore[reportPrivateUsage]
    assert label == ("ModelTransientError" if status is None else f"ModelTransientError-{status}")
