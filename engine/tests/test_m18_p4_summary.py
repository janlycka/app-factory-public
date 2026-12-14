"""P4: both builders save the whole report and reviews keep their shorter prompt."""

import html
from dataclasses import replace
from pathlib import Path

import pytest

from app_factory import builder, outside_builder, plugs, scenarios
from app_factory.config import Settings
from app_factory.runner import Engine
from app_factory.scripted import ScriptedModels, say, structured
from outside_fakes import APPROVE, Harness, Sink, oc_success, settings_for, stand_in

CUT = "… (cut; the whole report is in the run's artifacts as builder-summary.md)"


def _report(size: int) -> str:
    title = "# Build report\n\n"
    end = "\n\nAssumptions:\n- A single page is enough.\n"
    return title + "é" * (size - len(title) - len(end)) + end


def _expected(report: str) -> str:
    return report if len(report) <= 12_000 else report[: 12_000 - len(CUT)] + CUT


@pytest.mark.parametrize("size", [12_000, 12_001])
def test_builtin_report_and_artifact(tmp_settings: Settings, size: int) -> None:
    """P4: the built-in report fits the cap and its artifact preserves every character."""
    tmp_settings = replace(tmp_settings, record_path=tmp_settings.data_dir / "db" / "record.sqlite")
    report = _report(size)
    scenario = scenarios.load("false_done", tmp_settings.data_dir)
    script = scenario.models
    assert isinstance(script, ScriptedModels)
    script._replies["builder:r0:s4"] = say(report)
    engine = Engine(tmp_settings, plugs=scenario.plugs, models=script)
    try:
        run_id = engine.start("A tip calculator")
        assert engine.answer(run_id, "spec", dict(APPROVE), "test").waiting_for == "result"
        build = engine.state(run_id).values["builds"][-1]
        assert build["status"] == "done"
        assert build["summary"] == _expected(report)
        assert build["assumptions"] == ["A single page is enough."]
        artifact = tmp_settings.artifacts_dir / run_id / "builder-summary.md"
        assert artifact.read_text(encoding="utf-8") == report
    finally:
        engine.close()


@pytest.mark.parametrize(("size", "blocked"), [(12_000, False), (12_001, False), (12_001, True)])
def test_outside_report_and_artifact(tmp_path: Path, size: int, blocked: bool) -> None:
    """P4: the outside report uses the same cap and writes the same artifact."""
    report = _report(size)
    fake = stand_in(tmp_path / "bin", [oc_success(text=report)])
    harness = Harness(settings_for(tmp_path, fake.program))
    artifact = harness.artifacts / "builder-summary.md"
    if blocked:
        artifact.mkdir(parents=True)
    build = outside_builder.OutsideBuilder("opencode", fake.program, harness.settings).build(
        harness.request()
    )
    assert builder.SUMMARY_CHARS == 12_000
    assert build["status"] == "done"
    assert build["assumptions"] == ["A single page is enough."]
    if blocked:
        cut = "… (cut)"
        assert build["summary"] == report[: 12_000 - len(cut)] + cut
        assert list(harness.artifacts.glob("tmp*")) == []
    else:
        assert build["summary"] == _expected(report)
        assert artifact.read_text(encoding="utf-8") == report


def test_review_and_evaluation_b_share_the_2000_character_cut(tmp_path: Path) -> None:
    """P4: the review and evaluation B get the old prompt text through 2000 characters."""
    assert plugs.REVIEW_SUMMARY_CHARS == 2000
    prefix = "x" * 1997 + "<&>"
    before = plugs.review_message({}, {"summary": prefix}, {}, tmp_path, rules=None, image=None)
    after = plugs.review_message(
        {}, {"summary": prefix + "kept in the artifact"}, {}, tmp_path, rules=None, image=None
    )
    assert f"<build>\n{html.escape(prefix, quote=False)}\n</build>" in str(before.content)
    assert after.content == before.content


def test_scripted_review_also_cuts_the_summary(tmp_path: Path) -> None:
    """P4: the scripted reviewer sees the same first 2000 characters."""
    report = "x" * 2000 + "kept in the artifact"
    script = ScriptedModels({"reviewer:r0": structured(plugs.ReviewReply, {"findings": []})})
    request = plugs.ReviewRequest(
        run_id="run",
        workspace=tmp_path,
        spec={},
        build={"summary": report},
        checks={},
        round=0,
        models=script,
        sink=Sink(),
    )
    assert plugs.ScriptedReviewer().review(request) == []
    assert str(script.calls[0].messages[1].content).endswith("Build summary (data):\n" + "x" * 2000)
