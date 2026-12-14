"""C2: approvals from the CLI. Without `--auto-approve` a run stops at the spec; answers
from new processes take it through `learn` to `deliver`; a rejected spec stops the run;
an invalid answer is refused and the run stays waiting."""

from pathlib import Path

import pytest

from app_factory import cli
from app_factory.config import Settings
from app_factory.record import open_record
from app_factory.runner import Engine
from proc import run_factory, run_id_of


def _ok_stages(data: Path, run_id: str) -> list[str | None]:
    rec = open_record(data / "factory.sqlite")
    try:
        return [
            e.stage
            for e in rec.events_after(0, run_id)
            if e.type == "stage_finished" and e.data["outcome"] == "ok"
        ]
    finally:
        rec.close()


def test_answers_from_new_processes_go_through_learn_to_deliver(tmp_path: Path) -> None:
    data = tmp_path / "data"
    first = run_factory(["run", "a todo app"], data)
    assert first.returncode == 0, first.stderr
    run_id = run_id_of(first.stdout)
    assert "waiting for spec approval" in first.stdout
    assert _ok_stages(data, run_id) == ["intake", "shape", "layouts"]

    second = run_factory(["answer", run_id, "spec", "--approve"], data)
    assert second.returncode == 0, second.stderr
    assert "waiting for result approval" in second.stdout

    third = run_factory(
        ["answer", run_id, "result", "--correct", "Add a heading", "--reason", "No title"],
        data,
    )
    assert third.returncode == 0, third.stderr
    assert "status delivered" in third.stdout
    assert _ok_stages(data, run_id)[-3:] == ["approve_result", "learn", "deliver"]

    engine = Engine(Settings.for_data_dir(data, env_file=tmp_path / ".env"))
    try:
        values = engine.state(run_id).values
        assert values["proposed_rule"]["status"] == "proposed"
        assert values["result_decision"]["decision"] == "correct"
        assert values["result_decision"]["by"] == "cli"
        assert engine.record.has_approval(run_id, "spec", "approve")
        assert engine.record.has_approval(run_id, "result", "correct")
    finally:
        engine.close()


@pytest.fixture
def data(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    """The CLI in this process (faster than a subprocess) on a fresh data folder."""
    data = tmp_path / "data"
    monkeypatch.setenv("FACTORY_DATA_DIR", str(data))
    monkeypatch.setenv("FACTORY_ENV_FILE", str(tmp_path / ".env"))
    monkeypatch.delenv("FACTORY_SCENARIO", raising=False)
    return data


def _started(capsys: pytest.CaptureFixture[str]) -> str:
    assert cli.main(["run", "a todo app"]) == 0
    out = capsys.readouterr().out
    assert "waiting for spec approval" in out
    return run_id_of(out)


def _status(data: Path, run_id: str) -> str:
    rec = open_record(data / "factory.sqlite")
    try:
        summary = rec.run(run_id)
        assert summary is not None
        return summary.status + (f" {summary.stop_reason}" if summary.stop_reason else "")
    finally:
        rec.close()


def test_rejected_spec_stops_the_run(data: Path, capsys: pytest.CaptureFixture[str]) -> None:
    run_id = _started(capsys)
    assert cli.main(["answer", run_id, "spec", "--reject"]) == 0
    out = capsys.readouterr().out
    assert "stopped: spec-rejected" in out
    assert _status(data, run_id) == "stopped spec-rejected"
    assert "build" not in _ok_stages(data, run_id)


def test_invalid_answers_are_refused_and_the_run_stays_waiting(
    data: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    run_id = _started(capsys)
    # wrong kind: the run waits on the spec
    assert cli.main(["answer", run_id, "result", "--accept"]) == cli.EXIT_REFUSED
    assert "RunNotWaitingError" in capsys.readouterr().err
    assert _status(data, run_id) == "waiting"

    assert cli.main(["answer", run_id, "spec", "--approve"]) == 0
    assert "waiting for result approval" in capsys.readouterr().out

    # correct without a reason
    assert cli.main(["answer", run_id, "result", "--correct", "Add a heading"]) == 3
    err = capsys.readouterr().err
    assert "invalid answer: reason" in err
    assert "Add a heading" not in err  # never echoes the rejected input
    assert _status(data, run_id) == "waiting"
    # wrong kind again: the spec was answered already
    assert cli.main(["answer", run_id, "spec", "--approve"]) == cli.EXIT_REFUSED
    capsys.readouterr()
    assert _status(data, run_id) == "waiting"

    assert cli.main(["answer", run_id, "result", "--accept"]) == 0
    assert "status delivered" in capsys.readouterr().out


def test_usage_errors_exit_2(data: Path, capsys: pytest.CaptureFixture[str]) -> None:
    assert cli.main([]) == cli.EXIT_USAGE
    assert cli.main(["answer", "r-20261204-000000", "spec"]) == cli.EXIT_USAGE
    assert cli.main(["answer", "r-20261204-000000", "spec", "--approve"]) == 3
