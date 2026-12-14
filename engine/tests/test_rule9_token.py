"""C5a, hard rule 9 (token): every route answers 401 without the token or with a wrong one.

Only guard tests live here: with `-p off_rule9_token` every test must fail. The routes are
taken from `app.routes`, so a new route cannot be missed. `/events` gets `until_seq=0` so
that, with the guard off, the stream ends at once instead of polling forever.
"""

from __future__ import annotations

from typing import Any

import pytest
from fastapi.testclient import TestClient
from starlette.routing import Route

from fakes_api import TOKEN, make_app

APP, _, _ = make_app()

ROUTES: list[tuple[str, str]] = sorted(
    (method, route.path)
    for route in APP.routes
    if isinstance(route, Route)
    for method in (route.methods or set())
    if method != "HEAD"
)

BAD_HEADERS: dict[str, dict[str, str]] = {
    "none": {},
    "wrong": {"Authorization": "Bearer not-the-token"},
    "no-bearer": {"Authorization": TOKEN},
    "lowercase-bearer": {"Authorization": f"bearer {TOKEN}"},
    "token-prefix": {"Authorization": f"Bearer {TOKEN[:-1]}"},
}


def _call(method: str, path: str, headers: dict[str, str]) -> int:
    url = path.replace("{run_id}", "r-wait-spec")
    kwargs: dict[str, Any] = {"headers": headers}
    if url == "/events":
        kwargs["params"] = {"until_seq": 0}
    if method == "POST" and url == "/runs":
        kwargs["json"] = {"idea": "a todo app"}
    elif method == "POST" and url.endswith("/answer"):
        kwargs["json"] = {"kind": "spec", "answer": {"decision": "approve"}}
    with TestClient(APP) as client:
        return client.request(method, url, **kwargs).status_code


@pytest.mark.parametrize("method,path", ROUTES, ids=[f"{m} {p}" for m, p in ROUTES])
@pytest.mark.parametrize("bad", sorted(BAD_HEADERS))
def test_route_refuses_without_the_right_token(method: str, path: str, bad: str) -> None:
    assert _call(method, path, BAD_HEADERS[bad]) == 401


def test_every_expected_route_is_guarded() -> None:
    expected = {
        ("GET", "/info"),
        ("GET", "/graph"),
        ("GET", "/runs"),
        ("POST", "/runs"),
        ("GET", "/runs/{run_id}"),
        ("POST", "/runs/{run_id}/answer"),
        ("POST", "/runs/{run_id}/resume"),
        ("GET", "/events"),
        ("GET", "/settings/models"),
        ("PUT", "/settings/models"),
        ("DELETE", "/settings/models"),
        ("POST", "/settings/models/test"),
    }
    assert expected <= set(ROUTES)
    assert all(_call(m, p, {}) == 401 for m, p in expected)


# The token is checked before routing and before the body is read: a malformed body, an
# unknown path or a wrong method without the token answers 401, not 422, 404 or 405.


def _raw(method: str, path: str, **kwargs: Any) -> tuple[int, Any]:
    with TestClient(APP) as client:
        resp = client.request(method, path, **kwargs)
        return resp.status_code, resp.json() if resp.content else None


@pytest.mark.parametrize("path", ["/runs", "/runs/r-wait-spec/answer"])
def test_malformed_body_without_the_token_is_401(path: str) -> None:
    status, body = _raw(
        "POST", path, content=b"{not json SECRET-BODY", headers={"Content-Type": "application/json"}
    )
    assert status == 401
    assert body == {"detail": {"error": "unauthorized"}}


@pytest.mark.parametrize("path", ["/nope", "/runs/r-wait-spec/nope", "/docs", "/openapi.json"])
def test_unknown_path_without_the_token_is_401(path: str) -> None:
    assert _raw("GET", path)[0] == 401


@pytest.mark.parametrize(
    "method,path", [("DELETE", "/runs"), ("PUT", "/graph"), ("GET", "/runs/r-wait-spec/resume")]
)
def test_wrong_method_without_the_token_is_401(method: str, path: str) -> None:
    assert _raw(method, path)[0] == 401
