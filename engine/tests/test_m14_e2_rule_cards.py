"""E2 (ADR-018 section 2): rule cards. `plan` records `target`, `rules_applied` and
`rules_overridden` once (a second run of plan changes nothing); `card.source` for `demo`,
`hand` and a learned rule (its run, app id and title, the correction; app null when the
record lacks the run); `applied_apps` counts distinct apps of delivered runs only,
`overridden_apps` distinct apps of any run that kept the override; `not_recorded_apps`
and `since` for runs from before; `GET /rules` and `GET /rules/{id}` carry `card`;
computing cards writes no rule file and no `rule_status` row."""

import dataclasses
import datetime as dt
import sqlite3
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient

from app_factory import api, graph, nodes, rule_cards, runner, scenarios
from app_factory.caps import Caps
from app_factory.config import Settings
from app_factory.record import Record, open_record
from app_factory.rulebook import Rule
from app_factory.runner import Engine

TOKEN = "m14-e2-test-token"
AUTH = {"Authorization": f"Bearer {TOKEN}"}
CORRECT = {
    "decision": "correct",
    "correction": "Put the add button next to the field",
    "reason": "I could not find the button",
}


@pytest.fixture
def engine(tmp_settings: Settings) -> Iterator[Engine]:
    e = Engine(tmp_settings)
    yield e
    e.close()


def _approve(engine: Engine, run_id: str, overrides: list[str] | None = None) -> None:
    pending = engine.view(run_id).pending or {}
    answer: dict[str, Any] = {
        "decision": "approve",
        "overrides": runner.proposed_overrides(pending) if overrides is None else overrides,
        "criteria": runner.proposed_criteria(pending),
    }
    engine.answer(run_id, "spec", answer, "api")


def _rule(rule_id: str, origin: str, **extra: Any) -> Rule:
    source: dict[str, Any] = {"from": origin, "date": "2026-12-05", "kind": "recorded"}
    source.update(extra.pop("source", {}))
    return Rule.model_validate(
        {
            "id": rule_id,
            "principle": "Say what the page is for.",
            "reason": "I could not tell",
            "status": "approved",
            "scope": "wording",
            "source": source,
            **extra,
        }
    )


# --- plan records its facts, once ---


def test_plan_records_target_and_rules_once(engine: Engine) -> None:
    run_id = engine.start("a todo app")
    assert engine.record.plan_facts(run_id) == {
        "target": None,
        "rules_applied": None,
        "rules_overridden": None,
    }
    _approve(engine, run_id)
    facts = engine.record.plan_facts(run_id)
    assert facts is not None
    values = engine.state(run_id).values
    assert facts["target"] == values["plan"]["target"] == "web-small"
    assert facts["rules_applied"] == [r["id"] for r in values["plan"]["rules"]]
    assert "demo-001" in facts["rules_applied"]
    assert facts["rules_overridden"] == []
    before = sqlite3.connect(engine.record.path).execute("SELECT * FROM runs").fetchall()
    # plan run again (a kill before its checkpoint): nothing changes
    nodes.plan(dict(values), engine.ctx)  # type: ignore[arg-type]
    assert (
        engine.record.set_plan_facts(
            run_id, facts["target"], facts["rules_applied"], facts["rules_overridden"]
        )
        is False
    )
    after = sqlite3.connect(engine.record.path).execute("SELECT * FROM runs").fetchall()
    assert after == before


def test_plan_records_an_accepted_override(tmp_settings: Settings) -> None:
    engine = Engine(dataclasses.replace(tmp_settings, scenario="override"))
    try:
        run_id = engine.start("a bare page")
        _approve(engine, run_id, overrides=[scenarios.DEMO_RULE_ID])
        facts = engine.record.plan_facts(run_id)
        assert facts is not None
        assert facts["rules_overridden"] == [scenarios.DEMO_RULE_ID]
        assert scenarios.DEMO_RULE_ID not in facts["rules_applied"]
    finally:
        engine.close()


# --- the source ---


def test_the_source_of_demo_hand_and_a_learned_rule(engine: Engine) -> None:
    run_id = engine.start("a shopping list")
    _approve(engine, run_id)
    engine.answer(run_id, "result", CORRECT, "api")
    app_id = engine.record.app_of(run_id)
    title = engine.app(str(app_id))["title"]
    learned = engine.rule("learned-001")
    assert learned["card"]["source"] == {
        "from": "run",
        "run_id": run_id,
        "app_id": app_id,
        "app_title": title,
        "correction": CORRECT["correction"],
        "date": learned["source"]["date"],
    }
    demo = engine.rule("demo-001")["card"]["source"]
    assert demo["from"] == "demo" and demo["run_id"] is None and demo["app_title"] is None
    hand = rule_cards.card(engine.record, _rule("hand-001", "hand"))["source"]
    assert hand == {
        "from": "hand",
        "run_id": None,
        "app_id": None,
        "app_title": None,
        "correction": None,
        "date": "2026-12-05",
    }


def test_a_learned_rule_whose_run_the_record_lacks_has_no_app(engine: Engine) -> None:
    rule = _rule(
        "learned-009",
        "run r-20261101-abcdef",
        source={"run_id": "r-20261101-abcdef"},
        example={"run_id": "r-20261101-abcdef", "correction": "bigger text"},
    )
    source = rule_cards.card(engine.record, rule)["source"]
    assert source["from"] == "run" and source["run_id"] == "r-20261101-abcdef"
    assert source["app_id"] is None and source["app_title"] is None
    assert source["correction"] == "bigger text"
    # an example that is plain text gives no correction
    plain = _rule("learned-010", "run r-20261101-abcdef", example="a plain example")
    assert rule_cards.card(engine.record, plain)["source"]["correction"] is None


# --- the counts, from rows written directly ---


def _run(rec: Record, run_id: str, status: str, created: str, app_of: str | None = None) -> str:
    rec.create_run(run_id, run_id, Caps())
    if status != "running":
        rec.set_status(run_id, status)  # type: ignore[arg-type]
    with sqlite3.connect(rec.path) as conn:
        conn.execute("UPDATE runs SET created_at = ? WHERE id = ?", (created, run_id))
        if app_of is not None:
            conn.execute(
                "UPDATE runs SET app_id = (SELECT app_id FROM runs WHERE id = ?) WHERE id = ?",
                (app_of, run_id),
            )
    return run_id


def test_counts_distinct_apps_delivered_only_and_not_recorded(tmp_path: Path) -> None:
    rec = open_record(tmp_path / "r.sqlite")
    try:
        # before M14: two delivered apps with nothing recorded, one stopped
        _run(rec, "r-old-1", "delivered", "2026-12-01T00:00:00.000Z")
        _run(rec, "r-old-2", "delivered", "2026-12-02T00:00:00.000Z")
        _run(rec, "r-old-3", "stopped", "2026-12-02T00:00:00.000Z")
        # from M14 on
        _run(rec, "r-a1", "delivered", "2026-12-07T00:10:00.000Z")
        _run(rec, "r-a2", "delivered", "2026-12-07T00:20:00.000Z", app_of="r-a1")  # same app
        _run(rec, "r-b1", "delivered", "2026-12-07T00:30:00.000Z")
        _run(rec, "r-c1", "stopped", "2026-12-07T00:40:00.000Z")
        _run(rec, "r-d1", "waiting", "2026-12-07T00:50:00.000Z")
        rec.set_plan_facts("r-a1", "web-small", ["demo-001", "demo-002"], [])
        rec.set_plan_facts("r-a2", "web-small", ["demo-001"], ["demo-002"])
        rec.set_plan_facts("r-b1", "web-small", ["demo-001"], [])
        rec.set_plan_facts("r-c1", "web-small", ["demo-003"], ["demo-002"])
        rec.set_plan_facts("r-d1", "web-small", ["demo-003"], ["demo-002"])
        rules = [_rule(i, "demo") for i in ("demo-001", "demo-002", "demo-003", "demo-004")]
        got = rule_cards.cards(rec, rules)
        counts = {
            k: (c["applied_apps"], c["overridden_apps"], c["not_recorded_apps"], c["since"])
            for k, c in got.items()
        }
        since = "2026-12-07T00:10:00.000Z"
        assert counts == {
            "demo-001": (2, 0, 2, since),  # app a (twice) and app b, delivered
            "demo-002": (1, 3, 2, since),  # applied in a1 only; overridden in a, c, d
            "demo-003": (0, 0, 2, since),  # in force only for runs not delivered
            "demo-004": (0, 0, 2, since),
        }
    finally:
        rec.close()


def test_with_nothing_recorded_since_is_null(tmp_path: Path) -> None:
    rec = open_record(tmp_path / "r.sqlite")
    try:
        _run(rec, "r-old-1", "delivered", "2026-12-01T00:00:00.000Z")
        card = rule_cards.card(rec, _rule("demo-001", "demo"))
        assert card["since"] is None and card["not_recorded_apps"] == 1
        assert card["applied_apps"] == 0 and card["overridden_apps"] == 0
    finally:
        rec.close()


# --- the API, read only ---


def _rule_files(settings: Settings) -> dict[str, tuple[int, int]]:
    return {
        p.name: (p.stat().st_mtime_ns, p.stat().st_size)
        for p in sorted(settings.rulebook_dir.glob("*"))
    }


def _status_rows(engine: Engine) -> int:
    with sqlite3.connect(engine.record.path) as conn:
        return int(conn.execute("SELECT COUNT(*) FROM rule_status").fetchone()[0])


def test_get_rules_and_get_rule_carry_card_and_write_nothing(engine: Engine) -> None:
    run_id = engine.start("a todo app")
    _approve(engine, run_id)
    engine.answer(run_id, "result", {"decision": "accept"}, "api")
    client = TestClient(api.create_app(engine, engine.record, TOKEN, graph.graph_description()))
    files, rows = _rule_files(engine.settings), _status_rows(engine)
    body = client.get("/rules", headers=AUTH).json()
    assert body["rules"] and all("card" in r for r in body["rules"])
    demo = next(r for r in body["rules"] if r["id"] == "demo-001")
    assert demo["card"]["applied_apps"] == 1
    assert demo["card"]["source"]["from"] == "demo"
    one = client.get("/rules/demo-001", headers=AUTH).json()
    assert one["card"] == demo["card"]
    approved = client.get("/rules", params={"status": "approved"}, headers=AUTH).json()
    assert all("card" in r for r in approved["rules"])
    assert _rule_files(engine.settings) == files
    assert _status_rows(engine) == rows
    assert dt.date.fromisoformat(demo["card"]["source"]["date"])
