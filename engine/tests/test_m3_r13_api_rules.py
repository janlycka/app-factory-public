"""R13: the rule routes of the local API (ADR-003 sections 7 and 13 item 11), with the real
engine, record and demo rulebook behind them. `GET /rules`, `GET /rules/{id}`, `POST
/rules/{id}/decision` (by `api`); 404 `rule not found`, 409 `rule state`, 422 `invalid rule`
naming fields or `invalid request`, never an input value; `GET /info` has `rule_problems`;
the new routes are in `app.routes` and answer 401 without the token. An id that does not
match the id pattern never becomes a file path."""

from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient

from app_factory import api, graph
from app_factory.config import Settings
from app_factory.runner import Engine

TOKEN = "r13-test-token"
AUTH = {"Authorization": f"Bearer {TOKEN}"}
CANARY = "CANARY-r13-input-5d1e"

RULE_FIELDS = {
    "id",
    "principle",
    "reason",
    "example",
    "counter_example",
    "applies_when",
    "targets",  # M30 (ADR-030)
    "scope",
    "checkable_from",
    "check",
    "priority_note",
    "status",
    "source",
    "group",
}
HISTORY_KEYS = {"at", "status", "decision", "by", "reason"}


@pytest.fixture
def engine(tmp_settings: Settings) -> Iterator[Engine]:
    eng = Engine(tmp_settings)
    yield eng
    eng.close()


@pytest.fixture
def client(engine: Engine) -> TestClient:
    app = api.create_app(engine, engine.record, TOKEN, graph.graph_description(), poll_seconds=0.05)
    return TestClient(app)


def _decide(client: TestClient, rule_id: str, body: dict[str, Any]) -> Any:
    return client.post(f"/rules/{rule_id}/decision", headers=AUTH, json=body)


# --- GET /rules ---


def test_rules_lists_every_rule_with_the_exact_fields(client: TestClient) -> None:
    resp = client.get("/rules", headers=AUTH)
    assert resp.status_code == 200
    body = resp.json()
    assert set(body) == {"rules"}
    rules = {r["id"]: r for r in body["rules"]}
    assert sorted(rules) == [f"demo-{n:03d}" for n in range(1, 14)]
    for r in rules.values():
        expected = RULE_FIELDS | {"card"} | ({"nearest"} if r["status"] == "proposed" else set())
        assert set(r) == expected, r["id"]
    assert rules["demo-009"]["status"] == "proposed"
    assert rules["demo-009"]["group"] == "taste"
    assert rules["demo-009"]["source"] == {
        "from": "demo",
        "date": "2026-12-04",
        "kind": "recorded",
        "run_id": None,
    }
    for near in rules["demo-009"]["nearest"]:
        assert set(near) == {"id", "principle", "status"}
    groups = {r["group"] for r in rules.values()}
    assert groups == {"taste", "house"}


def test_rules_filters_by_status(client: TestClient) -> None:
    proposed = client.get("/rules", headers=AUTH, params={"status": "proposed"}).json()["rules"]
    assert [r["id"] for r in proposed] == ["demo-009"]
    retired = client.get("/rules", headers=AUTH, params={"status": "retired"}).json()["rules"]
    assert [r["id"] for r in retired] == ["demo-010"]
    approved = client.get("/rules", headers=AUTH, params={"status": "approved"}).json()["rules"]
    assert len(approved) == 11  # demo-001 to 008 and the phone rules 011 to 013 (M16)
    assert all("nearest" not in r for r in approved)


def test_rules_with_an_unknown_status_is_422_naming_the_field(client: TestClient) -> None:
    resp = client.get("/rules", headers=AUTH, params={"status": CANARY})
    assert resp.status_code == 422
    assert resp.json() == {"detail": {"error": "invalid rule", "fields": ["status"]}}
    assert CANARY not in resp.text


# --- GET /rules/{id} ---


def test_one_rule_has_history_and_nearest(client: TestClient) -> None:
    resp = client.get("/rules/demo-009", headers=AUTH)
    assert resp.status_code == 200
    rule = resp.json()
    assert set(rule) == RULE_FIELDS | {"card", "history", "nearest"}  # card: M14
    assert rule["id"] == "demo-009"
    assert rule["history"], "the seed row"
    assert all(set(h) == HISTORY_KEYS for h in rule["history"])
    assert rule["history"][0]["decision"] == "seed"


def test_unknown_rule_is_404(client: TestClient) -> None:
    resp = client.get("/rules/nope-999", headers=AUTH)
    assert resp.status_code == 404
    assert resp.json() == {"detail": {"error": "rule not found"}}


def test_a_symlinked_rule_file_is_404_not_500(
    client: TestClient, engine: Engine, tmp_path: Path
) -> None:
    folder = engine.rulebook.folder
    outside = tmp_path / "outside-secret.md"
    outside.write_text((folder / "demo-009.md").read_text().replace("demo-009", "link-001"))
    (folder / "link-001.md").symlink_to(outside)
    for resp in (
        client.get("/rules/link-001", headers=AUTH),
        _decide(client, "link-001", {"decision": "approve"}),
    ):
        assert resp.status_code == 404
        assert resp.json() == {"detail": {"error": "rule not found"}}
    assert "status: proposed" in outside.read_text()


@pytest.mark.parametrize(
    "raw",
    [
        "..%2Fsecret",
        "%2E%2E",
        "README",
        "CLAUDE",
        "Demo-001",
        "demo-001.md",
        "-demo",
        "a" * 65,
        f"x{CANARY}",
    ],
)
def test_an_id_off_the_pattern_never_reads_a_file(
    client: TestClient, engine: Engine, raw: str
) -> None:
    # a rule file next to the rulebook folder, and a reserved name inside it
    (engine.settings.rulebook_dir.parent / "secret.md").write_text(
        (engine.settings.rulebook_dir / "demo-001.md").read_text()
    )
    (engine.settings.rulebook_dir / "README.md").write_text(
        (engine.settings.rulebook_dir / "demo-001.md").read_text()
    )
    for resp in (
        client.get(f"/rules/{raw}", headers=AUTH),
        _decide(client, raw, {"decision": "retire", "reason": "r"}),
    ):
        assert resp.status_code in (404, 422), raw
        assert CANARY not in resp.text
        assert "principle" not in resp.text


# --- POST /rules/{id}/decision ---


def test_approve_by_api_then_approve_again_is_409(client: TestClient) -> None:
    resp = _decide(client, "demo-009", {"decision": "approve"})
    assert resp.status_code == 200
    rule = resp.json()
    assert rule["status"] == "approved"
    assert set(rule) == RULE_FIELDS
    last = client.get("/rules/demo-009", headers=AUTH).json()["history"][-1]
    assert (last["decision"], last["status"], last["by"], last["reason"]) == (
        "approve",
        "approved",
        "api",
        "approved",
    )
    again = _decide(client, "demo-009", {"decision": "approve"})
    assert again.status_code == 409
    assert again.json() == {"detail": {"error": "rule state"}}


def test_reject_needs_a_reason_and_retires(client: TestClient) -> None:
    resp = _decide(client, "demo-009", {"decision": "reject"})
    assert resp.status_code == 422
    assert resp.json() == {"detail": {"error": "invalid rule", "fields": ["reason"]}}
    resp = _decide(client, "demo-009", {"decision": "reject", "reason": "not mine"})
    assert resp.status_code == 200
    assert resp.json()["status"] == "retired"
    last = client.get("/rules/demo-009", headers=AUTH).json()["history"][-1]
    assert (last["decision"], last["by"], last["reason"]) == ("reject", "api", "not mine")


def test_retire_an_approved_rule(client: TestClient) -> None:
    assert _decide(client, "demo-001", {"decision": "retire"}).status_code == 422
    resp = _decide(client, "demo-001", {"decision": "retire", "reason": "outdated"})
    assert resp.status_code == 200
    assert resp.json()["status"] == "retired"
    # retired is final
    assert _decide(client, "demo-001", {"decision": "approve"}).status_code == 409


def test_edit_replaces_fields_and_approves(client: TestClient) -> None:
    resp = _decide(
        client,
        "demo-009",
        {
            "decision": "edit",
            "reason": "clearer",
            "fields": {"principle": "Prefer native controls.", "example": {"a": "b"}},
        },
    )
    assert resp.status_code == 200
    rule = resp.json()
    assert rule["status"] == "approved"
    assert rule["principle"] == "Prefer native controls."
    assert rule["example"] == {"a": "b"}


@pytest.mark.parametrize(
    "fields,named",
    [
        ({"status": "approved"}, ["status"]),
        ({"id": "demo-099"}, ["id"]),
        ({"reason": CANARY}, ["reason"]),
        ({"scope": CANARY}, ["scope"]),
        ({"check": "("}, ["check"]),
        ({CANARY: "x"}, ["fields"]),
    ],
)
def test_edit_with_a_bad_field_is_422_naming_fields_only(
    client: TestClient, fields: dict[str, Any], named: list[str]
) -> None:
    resp = _decide(client, "demo-009", {"decision": "edit", "reason": "r", "fields": fields})
    assert resp.status_code == 422
    assert resp.json() == {"detail": {"error": "invalid rule", "fields": named}}
    assert CANARY not in resp.text
    assert client.get("/rules/demo-009", headers=AUTH).json()["status"] == "proposed"


@pytest.mark.parametrize(
    "body",
    [
        {"decision": CANARY},
        {"decision": "approve", CANARY: "x"},
        {"decision": "approve", "reason": 5},
        {"decision": "edit", "reason": "r", "fields": {"principle": 5}},
        {"decision": "edit", "reason": "r", "fields": {CANARY: 5}},
        {"decision": "edit", "reason": "r", "fields": [CANARY]},
        {},
    ],
)
def test_a_malformed_body_is_422_invalid_request(client: TestClient, body: dict[str, Any]) -> None:
    resp = _decide(client, "demo-009", body)
    assert resp.status_code == 422
    assert resp.json()["detail"]["error"] == "invalid request"
    assert CANARY not in resp.text
    assert client.get("/rules/demo-009", headers=AUTH).json()["status"] == "proposed"


def test_decision_on_an_unknown_rule_is_404(client: TestClient) -> None:
    resp = _decide(client, "nope-999", {"decision": "approve"})
    assert resp.status_code == 404
    assert resp.json() == {"detail": {"error": "rule not found"}}


# --- /info and the token ---


def test_info_counts_rule_problems(client: TestClient, engine: Engine) -> None:
    assert client.get("/info", headers=AUTH).json()["rule_problems"] == 0
    (engine.settings.rulebook_dir / "broken-001.md").write_text("---\nid: [\n---\n")
    info = client.get("/info", headers=AUTH).json()
    assert info["rule_problems"] == 1
    assert set(info) == {"mode", "version", "rule_problems", "server", "local"}  # M2: ADR-004 10.10


NEW_ROUTES = {
    ("GET", "/rules"),
    ("GET", "/rules/{rule_id}"),
    ("POST", "/rules/{rule_id}/decision"),
}


def test_the_token_test_sees_the_new_routes() -> None:
    import test_rule9_token

    assert set(test_rule9_token.ROUTES) >= NEW_ROUTES


@pytest.mark.parametrize("method,path", sorted(NEW_ROUTES))
def test_new_routes_refuse_without_the_token(
    client: TestClient, engine: Engine, method: str, path: str
) -> None:
    url = path.replace("{rule_id}", "demo-009")
    kwargs: dict[str, Any] = {}
    if method == "POST":
        kwargs["json"] = {"decision": "approve"}
    resp = client.request(method, url, **kwargs)
    assert resp.status_code == 401
    resp = client.request(method, url, headers={"Authorization": "Bearer wrong"}, **kwargs)
    assert resp.status_code == 401
    assert engine.rule("demo-009")["status"] == "proposed"
