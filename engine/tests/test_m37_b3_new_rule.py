"""M37 B3 (docs/milestones/M37.criteria.md): `POST /rules`, a rule written by hand. The engine
writes the rule file with `source: hand` and status `proposed` (hard rule 8: only a
person's approval makes it approved), under an id it makes itself (`hand-NNN`), inside the
rules folder only; it answers the rule, which then waits in To-dos like a learned one. Only
the form's fields are read: a `status`, an `id` or a `source` in the body is dropped. A bad
field is a 422 naming it, never echoing the value. Without the token: 401."""

import datetime as dt
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient

from app_factory import api, dashboard, graph, rulebook
from app_factory.config import Settings
from app_factory.runner import Engine

TOKEN = "m37-b3-test-token"
AUTH = {"Authorization": f"Bearer {TOKEN}"}
CANARY = "CANARY-m37-b3-5e2a"

GOOD = {
    "principle": "A page says what it is for.",
    "reason": "I could not tell what the timer page did.",
    "scope": "wording",
}


@pytest.fixture
def engine(tmp_settings: Settings) -> Iterator[Engine]:
    eng = Engine(tmp_settings)
    yield eng
    eng.close()


@pytest.fixture
def client(engine: Engine) -> TestClient:
    app = api.create_app(engine, engine.record, TOKEN, graph.graph_description(), poll_seconds=0.05)
    return TestClient(app)


def _post(client: TestClient, body: Any, headers: dict[str, str] | None = None) -> Any:
    return client.post("/rules", headers=AUTH if headers is None else headers, json=body)


def _files(folder: Path) -> set[str]:
    return {p.name for p in folder.iterdir() if not p.name.startswith(".")}


def _tree(root: Path) -> set[str]:
    return {str(p.relative_to(root)) for p in root.rglob("*") if p.is_file()}


def test_a_hand_rule_is_written_proposed_with_source_hand(
    client: TestClient, engine: Engine
) -> None:
    before = _files(engine.rulebook.folder)
    body = {
        **GOOD,
        "applies_when": "a page has a title",
        "example": "the timer page: 'Count down to a time'",
        "group": "taste",
        "checkable_from": "screenshot",
    }
    resp = _post(client, body)
    assert resp.status_code == 201, resp.text
    rule = resp.json()
    assert rule["id"] == "hand-001"
    assert rule["status"] == "proposed"
    assert rule["source"]["from"] == "hand"
    assert rule["source"]["kind"] == "recorded"
    assert rule["source"]["run_id"] is None
    assert rule["source"]["date"] == dt.datetime.now(dt.UTC).date().isoformat()
    assert rule["principle"] == GOOD["principle"]
    assert rule["reason"] == GOOD["reason"]
    assert rule["applies_when"] == "a page has a title"
    assert rule["example"] == "the timer page: 'Count down to a time'"
    assert rule["scope"] == "wording"
    assert rule["group"] == "taste"
    assert rule["checkable_from"] == "screenshot"
    assert [h["decision"] for h in rule["history"]] == ["propose"]
    assert rule["history"][0]["status"] == "proposed"

    # The file, and only it, is new in the rules folder; it loads as the same rule.
    assert _files(engine.rulebook.folder) - before == {"hand-001.md"}
    stored = engine.rulebook.get("hand-001")
    assert stored.status == "proposed"
    assert stored.source.from_ == "hand"

    # It waits in To-dos (Requests) and in the proposed list, and is not usable.
    assert "hand-001" in [
        r["id"] for r in client.get("/rules?status=proposed", headers=AUTH).json()["rules"]
    ]
    assert "hand-001" in [i.get("rule_id") for i in dashboard.rule_items(engine)]
    assert not rulebook.is_usable(stored)


def test_ids_count_up_and_are_never_reused(client: TestClient, engine: Engine) -> None:
    assert _post(client, GOOD).json()["id"] == "hand-001"
    assert _post(client, GOOD).json()["id"] == "hand-002"
    # A retired (rejected) one keeps its number.
    client.post(
        "/rules/hand-002/decision", headers=AUTH, json={"decision": "reject", "reason": "no"}
    )
    assert _post(client, GOOD).json()["id"] == "hand-003"


@pytest.mark.parametrize(
    "extra",
    [
        {"status": "approved"},
        {"status": "retired"},
        {"id": "demo-001"},
        {"id": "../../escape"},
        {"source": {"from": "demo", "date": "2026-01-01", "kind": "recorded"}},
        {"history": [{"decision": "approve"}]},
        {"status": "approved", "id": "approved-by-body", "decided_by": "person"},
    ],
)
def test_status_id_and_source_in_the_body_are_ignored(
    client: TestClient, engine: Engine, extra: dict[str, Any]
) -> None:
    resp = _post(client, {**GOOD, **extra})
    assert resp.status_code == 201, resp.text
    rule = resp.json()
    assert rule["status"] == "proposed"
    assert rule["id"] == "hand-001"
    assert rule["source"]["from"] == "hand"
    assert engine.rulebook.get("hand-001").status == "proposed"
    # demo-001 untouched
    assert engine.rulebook.get("demo-001").source.from_ == "demo"


@pytest.mark.parametrize(
    "value",
    [
        "../../../outside",
        "/etc/passwd",
        "..\\..\\x",
        "CLAUDE.md",
        "a/b/../../../c.md",
    ],
)
def test_a_path_like_field_cannot_escape(
    client: TestClient, engine: Engine, tmp_path: Path, value: str
) -> None:
    before = _tree(tmp_path)
    folder = engine.rulebook.folder
    in_folder = _files(folder)
    resp = _post(client, {**GOOD, "principle": value, "applies_when": value, "example": value})
    assert resp.status_code == 201, resp.text
    assert resp.json()["id"] == "hand-001"
    # Only the new rule file (and the record's own files) changed; nothing outside the folder
    # was created under the rule's text.
    assert _files(folder) - in_folder == {"hand-001.md"}
    created = _tree(tmp_path) - before
    outside = {p for p in created if not (tmp_path / p).resolve().is_relative_to(folder.resolve())}
    assert all("outside" not in p and "passwd" not in p and "CLAUDE" not in p for p in outside), (
        outside
    )
    assert not (folder / "CLAUDE.md").exists()


@pytest.mark.parametrize(
    ("body", "field"),
    [
        ({k: v for k, v in GOOD.items() if k != "principle"}, "principle"),
        ({k: v for k, v in GOOD.items() if k != "reason"}, "reason"),
        ({k: v for k, v in GOOD.items() if k != "scope"}, "scope"),
        ({**GOOD, "principle": "   "}, "principle"),
        ({**GOOD, "reason": ""}, "reason"),
        ({**GOOD, "principle": f"two\nlines {CANARY}"}, "principle"),
        ({**GOOD, "applies_when": f"tab\there {CANARY}"}, "applies_when"),
        ({**GOOD, "scope": CANARY}, "scope"),
        ({**GOOD, "scope": None}, "scope"),
        ({**GOOD, "checkable_from": CANARY}, "checkable_from"),
        ({**GOOD, "group": "house"}, "group"),
        ({**GOOD, "group": CANARY}, "group"),
        ({**GOOD, "principle": "x" * 301}, "principle"),
        ({**GOOD, "reason": "x" * 2001}, "reason"),
        ({**GOOD, "example": "x" * 2001}, "example"),
        ({**GOOD, "principle": 7}, "principle"),
        ({**GOOD, "example": {"run_id": "r-1"}}, "example"),
    ],
)
def test_a_bad_field_is_a_422_naming_it(
    client: TestClient, engine: Engine, body: dict[str, Any], field: str
) -> None:
    before = _files(engine.rulebook.folder)
    resp = _post(client, body)
    assert resp.status_code == 422, resp.text
    named = resp.json()["detail"].get("fields", [])
    names = {f if isinstance(f, str) else f["loc"][-1] for f in named}
    assert field in names, resp.json()
    assert CANARY not in resp.text
    assert _files(engine.rulebook.folder) == before, "nothing written"


def test_not_an_object_is_a_422(client: TestClient) -> None:
    assert _post(client, ["principle"]).status_code == 422


@pytest.mark.parametrize(
    "headers",
    [{}, {"Authorization": "Bearer wrong-token"}, {"Authorization": TOKEN}],
)
def test_without_the_token_it_is_refused(
    client: TestClient, engine: Engine, headers: dict[str, str]
) -> None:
    before = _files(engine.rulebook.folder)
    resp = _post(client, GOOD, headers=headers)
    assert resp.status_code == 401
    assert _files(engine.rulebook.folder) == before


def test_the_route_is_listed(engine: Engine) -> None:
    app = api.create_app(engine, engine.record, TOKEN, graph.graph_description())
    assert ("POST", "/rules") in {
        (m, getattr(r, "path", "")) for r in app.routes for m in getattr(r, "methods", ())
    }
