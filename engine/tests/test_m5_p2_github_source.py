"""P2 (ADR-007 section 2): `GitHubIdeasSource` sends the token only to
`https://api.github.com`, follows no redirect, takes no proxy from the environment; one
commit sha per poll and `ref=<sha>` on every read; `If-None-Match` and a 304 reads nothing
more; raw media type; `Retry-After` honoured; only 404 counts as missing; only GET."""

from datetime import UTC, datetime, timedelta

import httpx
import pytest

from app_factory import ideas
from ideas_fixtures import REPO, TOKEN, FakeGitHub, row, spec

NOW = datetime(2026, 12, 7, 10, 0, tzinfo=UTC)


def _source(fake: FakeGitHub) -> ideas.GitHubIdeasSource:
    return ideas.GitHubIdeasSource(REPO, TOKEN, transport=fake.transport(), clock=lambda: NOW)


def test_one_sha_per_poll_and_ref_on_every_read() -> None:
    fake = FakeGitHub()
    sha = fake.commit([row(1, "tea")], {"throwaway/tea.md": spec("Tea")})
    snap = _source(fake).snapshot(None, None)
    assert snap is not None
    assert snap.marker == sha
    assert str(snap.spec_text("throwaway/tea.md")).startswith("# Tea")
    assert [r.url.path for r in fake.requests] == [
        f"/repos/{REPO}/commits/main",
        f"/repos/{REPO}/contents/ideas.db",
        f"/repos/{REPO}/contents/throwaway/tea.md",
    ]
    for r in fake.requests[1:]:
        assert r.url.params["ref"] == sha
        assert r.headers["accept"] == "application/vnd.github.raw"


def test_token_host_method_and_client_flags() -> None:
    fake = FakeGitHub()
    fake.commit([row(1)])
    source = _source(fake)
    snap = source.snapshot(None, None)
    assert snap is not None
    snap.spec_text("throwaway/gadget-001.md")
    assert fake.requests
    for r in fake.requests:
        assert r.method == "GET"
        assert r.url.scheme == "https" and r.url.host == "api.github.com"
        assert r.headers["authorization"] == f"Bearer {TOKEN}"
    client = ideas.github_client(ideas.GITHUB_API, TOKEN, fake.transport())
    assert client.follow_redirects is False
    assert client.trust_env is False
    assert client.timeout.read == ideas.GITHUB_TIMEOUT


def test_etag_and_304_read_nothing_more() -> None:
    fake = FakeGitHub()
    fake.commit([row(1)])
    source = _source(fake)
    snap = source.snapshot(None, None)
    assert snap is not None and snap.etag
    fake.requests.clear()
    assert source.snapshot(snap.marker, snap.etag) is None
    assert len(fake.requests) == 1
    assert fake.requests[0].headers["if-none-match"] == snap.etag


def test_a_redirect_is_not_followed() -> None:
    fake = FakeGitHub()
    fake.commit([row(1)])
    fake.override = lambda r: httpx.Response(
        301, headers={"location": "https://elsewhere.example/x"}
    )
    with pytest.raises(ideas.PollError) as info:
        _source(fake).snapshot(None, None)
    assert info.value.status == 301
    assert all(r.url.host == "api.github.com" for r in fake.requests)
    assert len(fake.requests) == 1


@pytest.mark.parametrize(
    "headers,expected",
    [
        ({"retry-after": "120"}, NOW + timedelta(seconds=120)),
        (
            {"x-ratelimit-remaining": "0", "x-ratelimit-reset": str(int(NOW.timestamp()) + 600)},
            NOW + timedelta(seconds=600),
        ),
    ],
)
def test_rate_limit_sets_retry_at(headers: dict[str, str], expected: datetime) -> None:
    fake = FakeGitHub()
    fake.commit([row(1)])
    for status in (403, 429):
        fake.override = lambda r, s=status: httpx.Response(s, headers=headers, text="SECRET BODY")
        with pytest.raises(ideas.PollError) as info:
            _source(fake).snapshot(None, None)
        assert info.value.status == status
        assert info.value.retry_at == expected
        assert "SECRET BODY" not in str(info.value)


def test_only_404_counts_as_missing() -> None:
    fake = FakeGitHub()
    fake.commit([row(1)], {})
    snap = _source(fake).snapshot(None, None)
    assert snap is not None
    assert snap.spec_text("throwaway/gadget-001.md") is ideas.MISSING
    fake.override = lambda r: httpx.Response(500) if r.url.path.endswith("gadget-001.md") else None
    with pytest.raises(ideas.PollError) as info:
        snap.spec_text("throwaway/gadget-001.md")
    assert info.value.status == 500


def test_failed_commit_read_is_a_poll_error_without_the_body_or_token() -> None:
    fake = FakeGitHub()
    fake.commit([row(1)])
    fake.override = lambda r: httpx.Response(502, text=f"echo {TOKEN}")
    with pytest.raises(ideas.PollError) as info:
        _source(fake).snapshot(None, None)
    assert TOKEN not in str(info.value)
    assert TOKEN not in info.value.reason


def test_network_failure_is_a_poll_error() -> None:
    def boom(request: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError("down", request=request)

    source = ideas.GitHubIdeasSource(REPO, TOKEN, transport=httpx.MockTransport(boom))
    with pytest.raises(ideas.PollError) as info:
        source.snapshot(None, None)
    assert info.value.status is None
    assert "ConnectError" in info.value.reason


def test_missing_db_is_a_poll_error() -> None:
    fake = FakeGitHub()
    fake.commit([row(1)])
    fake.override = lambda r: httpx.Response(404) if r.url.path.endswith("/ideas.db") else None
    with pytest.raises(ideas.PollError) as info:
        _source(fake).snapshot(None, None)
    assert info.value.status == 404


def test_proxy_variables_are_ignored(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("HTTPS_PROXY", "http://127.0.0.1:9")
    monkeypatch.setenv("ALL_PROXY", "http://127.0.0.1:9")
    client = ideas.github_client(ideas.GITHUB_API, TOKEN, None)
    try:
        assert client.trust_env is False
        assert not client._mounts  # no proxy transport mounted from the environment
    finally:
        client.close()


@pytest.mark.parametrize("repo", ["no-slash", "a/b/c", "../x", "a/..", "a b/c", ""])
def test_bad_repo_names_are_refused(repo: str) -> None:
    with pytest.raises(ValueError):
        ideas.GitHubIdeasSource(repo, TOKEN)
