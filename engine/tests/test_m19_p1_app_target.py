"""P1 (ADR-022 section 2): the app route reports the run and target of its delivered head."""

from collections.abc import Iterator
from typing import Any

import pytest
from fastapi.testclient import TestClient

from app_factory import api, graph
from app_factory.caps import Caps
from app_factory.config import Settings
from app_factory.record import Record
from apps_helpers import Harness, harness

TOKEN = "p1-app-target-test-token"
AUTH = {"Authorization": f"Bearer {TOKEN}"}
FIRST = "r-20261209-aaaaaa"
FOLLOW_UP = "r-20261209-bbbbbb"
IN_PROGRESS = "r-20261209-cccccc"
FIRST_HEAD = "a" * 40
FOLLOW_UP_HEAD = "b" * 40


@pytest.fixture
def h(tmp_settings: Settings) -> Iterator[Harness]:
    out = harness(tmp_settings)
    try:
        yield out
    finally:
        out.engine.close()


def _app(h: Harness, app_id: str) -> dict[str, Any]:
    engine = h.engine
    with TestClient(
        api.create_app(engine, engine.record, TOKEN, graph.graph_description())
    ) as client:
        response = client.get(f"/apps/{app_id}", headers=AUTH)
    assert response.status_code == 200, response.text
    return response.json()


def _deliver(record: Record, run_id: str, head: str) -> None:
    record.set_commit(run_id, head)
    record.set_status(run_id, "delivered")


@pytest.mark.parametrize(
    ("target", "delivered"),
    [("web-small", True), ("flutter-android", True), ("flutter-android", False), (None, True)],
    ids=["web", "phone", "undelivered", "unrecorded-target"],
)
def test_p1_app_fields(h: Harness, target: str | None, delivered: bool) -> None:
    record = h.engine.record
    app_id = record.create_run(FIRST, "a tea timer", Caps())
    if target is not None:
        record.set_plan_facts(FIRST, target, [], [])
    if delivered:
        _deliver(record, FIRST, FIRST_HEAD)

    app = _app(h, app_id)
    assert app["head"] == (FIRST_HEAD if delivered else None)
    assert app["delivered_run"] == (FIRST if delivered else None)
    assert app["target"] == (target if delivered else None)


def test_p1_uses_the_delivered_head_while_a_newer_follow_up_runs(h: Harness) -> None:
    record = h.engine.record
    app_id = record.create_run(FIRST, "a tea timer", Caps())
    record.set_plan_facts(FIRST, "web-small", [], [])
    _deliver(record, FIRST, FIRST_HEAD)
    record.create_follow_up(
        FOLLOW_UP, app_id, "make it a phone app", "feature", Caps(), basis_run=FIRST, first_input={}
    )
    record.set_plan_facts(FOLLOW_UP, "flutter-android", [], [])
    _deliver(record, FOLLOW_UP, FOLLOW_UP_HEAD)
    record.create_follow_up(
        IN_PROGRESS,
        app_id,
        "add more timers",
        "feature",
        Caps(),
        basis_run=FOLLOW_UP,
        first_input={},
    )
    record.set_plan_facts(IN_PROGRESS, "web-small", [], [])

    app = _app(h, app_id)
    assert app["state"] == "building"
    assert app["runs"][0]["run_id"] == IN_PROGRESS
    assert app["head"] == FOLLOW_UP_HEAD
    assert app["delivered_run"] == FOLLOW_UP
    assert app["target"] == "flutter-android"
