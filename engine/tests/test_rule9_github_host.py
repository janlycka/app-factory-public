"""P8, hard rule 9 (ADR-007 sections 2, 8): the GitHub token goes only to
`https://api.github.com`. A source configured with any other base URL refuses before any
request, so the token is never sent.

Only guard tests live here: with `-p off_rule9_github_host` (which makes the client builder
accept any host) every test must fail."""

import httpx
import pytest

from app_factory import ideas
from app_factory.config import IdeasSettings
from app_factory.errors import HostNotAllowedError
from app_factory.record import Record
from ideas_fixtures import REPO, TOKEN

FOREIGN = [
    "https://api.github.com.example.com",
    "http://api.github.com",
    "https://evil.example",
    "https://api.github.com:8443",
    "https://user@api.github.com",
]


def _recording() -> tuple[list[httpx.Request], httpx.MockTransport]:
    seen: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append(request)
        return httpx.Response(200, json={"sha": "0" * 40})

    return seen, httpx.MockTransport(handler)


@pytest.mark.parametrize("base_url", FOREIGN)
def test_a_foreign_host_is_refused_before_any_request(base_url: str) -> None:
    seen, transport = _recording()
    source = ideas.GitHubIdeasSource(REPO, TOKEN, base_url=base_url, transport=transport)
    with pytest.raises(HostNotAllowedError):
        source.snapshot(None, None)
    assert seen == []


@pytest.mark.parametrize("base_url", FOREIGN)
def test_the_client_builder_refuses_a_foreign_host(base_url: str) -> None:
    with pytest.raises(HostNotAllowedError):
        ideas.github_client(base_url, TOKEN, None)


def test_a_poll_never_sends_the_token_to_a_foreign_host(record: Record) -> None:
    seen, transport = _recording()
    source = ideas.GitHubIdeasSource(
        REPO, TOKEN, base_url="https://evil.example", transport=transport
    )
    service = ideas.IdeasService(record, IdeasSettings(repo=REPO), source, hooks=None)
    status = service.poll()
    assert seen == []
    assert status["last_error"] is not None
    assert TOKEN not in str(status)
