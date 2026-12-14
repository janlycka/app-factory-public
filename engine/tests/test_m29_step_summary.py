"""M29 D1, D2: each build, fix, follow-up feature and bug-fix step of a run gets a short
summary in plain words, built from the run's own records (the criteria that started
passing, the checks that failed before it, the follow-up's text, the files changed), at
most about 60 words, with no model call. It rides on `StageRow.summary` in the run view the
desktop already fetches (`GET /runs/{id}`); an older run without those records gives no
summary, never an error. The state below is shaped after run r-20261211-bec15a (a phone
app whose emulator start failed in three rounds)."""

from collections.abc import Iterator
from datetime import UTC, datetime
from typing import Any

import pytest
from fastapi.testclient import TestClient
from langchain_core.runnables import RunnableConfig

from app_factory import api, graph, step_summary
from app_factory.config import Settings
from app_factory.runner import Engine, auto_approve
from app_factory.types import StageRow

TOKEN = "m29-d-token"
AUTH = {"Authorization": f"Bearer {TOKEN}"}
T0 = datetime(2026, 12, 12, 1, 0, 0, tzinfo=UTC)
LIMIT = step_summary.MAX_WORDS


def _items(passing: set[str], failing: dict[str, str]) -> list[dict[str, Any]]:
    names = ["pub-get", "flutter-analyze", "criterion:c01", "criterion:c02", "criterion:c03"]
    names += ["flutter-test", "flutter-build-debug", "emulator-run"]
    out: list[dict[str, Any]] = []
    for name in names:
        if name in passing:
            out.append({"name": name, "passed": True, "detail": "", "seconds": 1.0})
        elif name in failing:
            out.append({"name": name, "passed": False, "detail": failing[name], "seconds": 1.0})
    return out


SPEC = {
    "title": "Quick Open",
    "criteria": [
        {"id": "c01", "says": "Tapping Open with an empty field shows an error and adds nothing."},
        {"id": "c02", "says": "The address field starts with https:// on a fresh app."},
        {"id": "c03", "says": "The list keeps the last five addresses, newest first."},
    ],
}
FIXED_OK = {"pub-get", "flutter-analyze", "flutter-test", "flutter-build-debug"}


def _state() -> dict[str, Any]:
    return {
        "run_id": "r-20261212-0a0b0c",
        "idea": "A small phone app that opens web addresses.",
        "spec": SPEC,
        "builds": [
            {"round": 0, "files": ["lib/main.dart", "pubspec.yaml"], "summary": "I built it."},
            {
                "round": 1,
                "files": ["android/app/src/main/AndroidManifest.xml", "lib/main.dart"],
                "summary": "I fixed it.",
            },
        ],
        "checks": [
            {
                "round": 0,
                "passed": False,
                "items": _items(
                    FIXED_OK | {"criterion:c01", "criterion:c02"},
                    {"criterion:c03": "expected 5 rows", "emulator-run": "did not start"},
                ),
            },
            {
                "round": 1,
                "passed": True,
                "items": _items(
                    FIXED_OK
                    | {"criterion:c01", "criterion:c02", "criterion:c03"}
                    | {"emulator-run"},
                    {},
                ),
            },
        ],
        "reviews": [
            {
                "round": 0,
                "findings": [
                    {"rule_id": "r1", "what": "The Open button is too small", "reason": "x"}
                ],
            }
        ],
    }


def _words(text: str) -> int:
    return len(text.split())


# --- D1: the summary's content ---


def test_d1_the_first_build_says_how_many_criteria_pass_what_fails_and_what_changed() -> None:
    text = step_summary.step_summary(_state(), 0)
    assert text is not None
    assert text.startswith("Built the first version.")
    assert "2 of 3 criteria pass" in text
    assert "the app starts on the emulator" in text
    assert "'The list keeps the last five addresses, newest first.'" in text
    assert "lib/main.dart" in text and "pubspec.yaml" in text
    assert _words(text) <= LIMIT


def test_d1_a_fix_round_names_what_it_was_for_what_now_passes_and_the_files() -> None:
    text = step_summary.step_summary(_state(), 1)
    assert text is not None
    assert text.startswith("Fix round 1 for:")
    # what it was for: the failing criterion, the failing check, the review finding
    assert "the app starts on the emulator" in text
    assert "Now passing:" in text
    assert "The list keeps the last five addresses, newest first." in text
    assert "3 of 3 criteria pass" in text
    assert "AndroidManifest.xml" in text
    assert "failing" not in text.split("criteria pass")[-1]  # nothing still fails
    assert _words(text) <= LIMIT


def test_d1_a_follow_up_feature_and_a_bug_fix_say_what_was_asked() -> None:
    feature = {**_state(), "kind": "feature"}
    text = step_summary.step_summary(feature, 0, request="Add a  dark\nmode switch")
    assert text is not None and text.startswith("Added the feature: 'Add a dark mode switch'.")
    fix = {**_state(), "kind": "fix"}
    text = step_summary.step_summary(fix, 0, request="The list forgets addresses")
    assert text is not None
    assert text.startswith("Fixed the reported bug: 'The list forgets addresses'.")


def test_d1_long_texts_are_clipped_and_the_whole_stays_within_the_limit() -> None:
    state = _state()
    long_says = " ".join(f"word{i}" for i in range(80))
    state["spec"] = {
        "criteria": [{"id": f"c0{i}", "says": long_says} for i in (1, 2, 3)],
    }
    state["builds"][0]["files"] = [f"lib/file_{i}_with_a_long_name.dart" for i in range(40)]
    state["reviews"][0]["findings"] = [
        {"rule_id": "r", "what": long_says, "reason": "x"} for _ in range(10)
    ]
    for rnd in (0, 1):
        text = step_summary.step_summary(state, rnd, request=long_says)
        assert text is not None
        assert _words(text) <= LIMIT, text
    text = step_summary.step_summary(state, 0)
    assert text is not None and "more files" in text


def test_d1_builder_output_is_not_used_and_no_model_is_called() -> None:
    # the builder's own words are its claim, not a record (hard rule 11)
    state = _state()
    state["builds"][0]["summary"] = "MARKER-BUILDER-SAID everything works"
    text = step_summary.step_summary(state, 0)
    assert text is not None and "MARKER-BUILDER-SAID" not in text


# --- D2: old or odd records give no summary, never an error ---


@pytest.mark.parametrize(
    "values",
    [
        {},
        {"builds": None},
        {"builds": "x"},
        {"builds": [{"round": 1}]},
        {"builds": ["x", 3]},
        {"builds": [{"round": 0, "files": "lib/x"}], "checks": "y", "spec": 3},
        {"builds": [{"round": 0}], "checks": [{"round": 0, "items": [None, {"name": 4}]}]},
    ],
)
def test_d2_missing_or_odd_records_give_no_summary_and_no_error(values: dict[str, Any]) -> None:
    text = step_summary.step_summary(values, 0)
    assert text is None or isinstance(text, str)
    if not isinstance(values.get("builds"), list) or not any(
        isinstance(b, dict) and b.get("round") == 0 for b in values["builds"]
    ):
        assert text is None


def test_d2_only_the_last_attempt_of_each_build_round_gets_the_summary() -> None:
    def row(stage: str, rnd: int, attempt: int) -> StageRow:
        return StageRow(stage=stage, round=rnd, attempt=attempt, started_at=T0)

    rows = [
        row("shape", 0, 1),
        row("build", 0, 1),
        row("build", 0, 2),
        row("checks", 0, 1),
        row("build", 1, 1),
        row("build", 2, 1),  # no record of round 2 (a run stopped in it)
    ]
    out = step_summary.with_summaries(rows, _state(), request=None)
    got = [(r.stage, r.round, r.attempt, r.summary is not None) for r in out]
    assert got == [
        ("shape", 0, 1, False),
        ("build", 0, 1, False),
        ("build", 0, 2, True),
        ("checks", 0, 1, False),
        ("build", 1, 1, True),
        ("build", 2, 1, False),
    ]
    assert step_summary.with_summaries(rows, None, request=None) == rows


# --- D2: through the route the desktop already uses ---


@pytest.fixture
def engine(tmp_settings: Settings) -> Iterator[Engine]:
    e = Engine(tmp_settings)
    yield e
    e.close()


def test_d2_the_run_view_carries_the_summary_on_the_build_row(engine: Engine) -> None:
    run_id = engine.start("a shopping list")
    auto_approve(engine, run_id)
    client = TestClient(api.create_app(engine, engine.record, TOKEN, graph.graph_description()))
    resp = client.get(f"/runs/{run_id}", headers=AUTH)
    assert resp.status_code == 200
    stages = resp.json()["stages"]
    builds = [s for s in stages if s["stage"] == "build"]
    assert builds, stages
    for s in builds:
        assert isinstance(s["summary"], str)
        assert s["summary"].startswith(("Built the first version.", "Fix round"))
        assert _words(s["summary"]) <= LIMIT
    assert all(s["summary"] is None for s in stages if s["stage"] != "build")


def test_d2_a_run_whose_state_has_no_build_records_shows_none(engine: Engine) -> None:
    run_id = engine.start("a shopping list")
    auto_approve(engine, run_id)
    cfg: RunnableConfig = {"configurable": {"thread_id": run_id}}
    engine.graph.update_state(cfg, {"builds": [], "checks": []}, as_node="deliver")
    view = engine.view(run_id)
    assert [s.summary for s in view.stages] == [None] * len(view.stages)
