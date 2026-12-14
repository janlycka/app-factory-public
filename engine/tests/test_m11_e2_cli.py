"""E2 (ADR-017 section 2.3): the CLI. `factory answer <run> spec --approve --builder
opencode` prints the warning, sends the flag and the run builds with the stand-in; an
unknown name exits 3 with the field named; usage text lists `--builder` for `answer` and
`eval c`. In this process, on the scripted model; no OpenCode is started."""

import json
from pathlib import Path
from typing import Any

import pytest

from app_factory import cli, eval_c, outside_builder
from app_factory.config import Settings
from app_factory.eval_c import SetOptions
from app_factory.runner import Engine
from outside_fakes import oc_success, stand_in


@pytest.fixture
def data(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    """The CLI in this process on a fresh data folder, the stand-in as OpenCode."""
    data = tmp_path / "data"
    fake = stand_in(tmp_path / "bin", [oc_success()])
    monkeypatch.setenv("FACTORY_DATA_DIR", str(data))
    monkeypatch.setenv("FACTORY_ENV_FILE", str(tmp_path / ".env"))
    monkeypatch.setenv("FACTORY_OPENCODE_BIN", str(fake.program))
    monkeypatch.delenv("FACTORY_SCENARIO", raising=False)
    monkeypatch.delenv("FACTORY_BUILDER", raising=False)
    return data


def _started(capsys: pytest.CaptureFixture[str]) -> str:
    assert cli.main(["run", "a todo app"]) == 0
    out = capsys.readouterr().out
    assert "waiting for spec approval" in out
    return out.split("run ", 1)[1].split(":", 1)[0]


def _engine(data: Path, tmp_path: Path) -> Engine:
    return Engine(Settings.for_data_dir(data, env_file=tmp_path / ".env"))


def test_answer_with_an_outside_builder_prints_the_warning_and_builds_with_it(
    data: Path, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    run_id = _started(capsys)
    code = cli.main(["answer", run_id, "spec", "--approve", "--builder", "opencode"])
    out = capsys.readouterr().out
    assert code == 0, out
    lines = out.splitlines()
    warning = f"builder opencode: {outside_builder.WARNING}"
    assert any(line.endswith(warning) for line in lines)
    # the warning comes before anything about the run
    first_run_line = next(i for i, line in enumerate(lines) if f"run {run_id}" in line)
    assert lines.index(next(line for line in lines if warning in line)) < first_run_line
    count = (tmp_path / "bin" / "state" / "count").read_text()
    assert int(count) >= 1  # the stand-in built
    engine = _engine(data, tmp_path)
    try:
        values = engine.state(run_id).values
        assert values["spec_approval"]["builder"] == "opencode"
        assert values["spec_approval"]["builder_warning"] == outside_builder.WARNING
        assert values["plan"]["builder"] == "opencode"
        assert values["builds"][0]["outside"]["builder"] == "opencode"
        chosen = [
            e.data for e in engine.record.events_after(0, run_id) if e.type == "builder_chosen"
        ]
        assert chosen == [{"builder": "opencode", "warning": True}]
    finally:
        engine.close()


def test_native_prints_no_warning(
    data: Path, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    run_id = _started(capsys)
    assert cli.main(["answer", run_id, "spec", "--approve", "--builder", "native"]) == 0
    assert outside_builder.WARNING not in capsys.readouterr().out
    assert not (tmp_path / "bin" / "state" / "count").exists()  # the stand-in never ran
    engine = _engine(data, tmp_path)
    try:
        assert engine.state(run_id).values["plan"]["builder"] == "native"
    finally:
        engine.close()


def test_an_unknown_builder_exits_3_with_the_field_named(
    data: Path, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    run_id = _started(capsys)
    code = cli.main(["answer", run_id, "spec", "--approve", "--builder", "grok"])
    err = capsys.readouterr().err
    assert code == cli.EXIT_REFUSED
    assert "invalid answer: builder" in err
    assert "grok" not in err  # the field is named, never the rejected value
    engine = _engine(data, tmp_path)
    try:
        assert engine.view(run_id).waiting_for == "spec"
    finally:
        engine.close()


def test_builder_on_a_result_answer_is_a_usage_error(
    data: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    run_id = _started(capsys)
    assert cli.main(["answer", run_id, "result", "--accept", "--builder", "opencode"]) == 2


def test_usage_lists_builder_for_answer_and_eval_c(capsys: pytest.CaptureFixture[str]) -> None:
    assert cli.__doc__ is not None
    doc = cli.__doc__
    answer = doc[doc.index("factory answer <run> spec") : doc.index("factory answer <run> result")]
    assert "--builder NAME" in answer
    smoke = doc[doc.index("factory eval c smoke") : doc.index("factory eval c run")]
    full = doc[doc.index("factory eval c run") : doc.index("factory eval c recovery")]
    assert "--builder NAME" in smoke and "--builder NAME" in full
    for args in (
        ["answer", "--help"],
        ["eval", "c", "smoke", "--help"],
        ["eval", "c", "run", "--help"],
    ):
        assert cli.main(args) == 0  # `main` turns argparse's exit into its code
        assert "--builder NAME" in capsys.readouterr().out


def test_eval_c_passes_the_builder_to_smoke_and_run(
    data: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(cli, "EVAL_DOCS", tmp_path / "docs-evals")
    got: list[SetOptions] = []

    def fake_run_set(settings: Settings, options: SetOptions, **kw: Any) -> Path:
        got.append(options)
        folder = eval_c.set_dir(settings, f"20261207-0100-{options.kind}-01234567")
        folder.mkdir(parents=True, exist_ok=True)
        (folder / eval_c.WRITE_UP_FILE).write_text("# write-up\n")
        (folder / eval_c.SUMMARY_FILE).write_text(json.dumps({"stopped": None}))
        return folder

    monkeypatch.setattr(eval_c, "run_set", fake_run_set)
    assert cli.main(["eval", "c", "smoke", "--builder", "opencode"]) == 0
    assert cli.main(["eval", "c", "run", "--builder", "opencode", "--continue", "S"]) == 0
    assert cli.main(["eval", "c", "run"]) == 0
    assert [o.builder for o in got] == ["opencode", "opencode", None]
