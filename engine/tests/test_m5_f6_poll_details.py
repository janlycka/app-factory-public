"""F6 (M5 review): a poll does not read the source while `retry_after` is in the future; an
HTTP-date `Retry-After` is parsed; a 403 without rate-limit headers is a plain failure."""

from datetime import UTC, datetime, timedelta
from email.utils import format_datetime
from pathlib import Path

import httpx
import pytest

from app_factory import ideas
from app_factory.config import IdeasSettings
from app_factory.record import Record
from ideas_fixtures import REPO, TOKEN, FakeGitHub, row, write_folder

NOW = datetime(2026, 12, 7, 10, 0, tzinfo=UTC)


class Clock:
    def __init__(self) -> None:
        self.now = NOW

    def __call__(self) -> datetime:
        return self.now


class CountingSource(ideas.LocalIdeasSource):
    def __init__(self, folder: Path) -> None:
        super().__init__(folder)
        self.snapshots = 0

    def snapshot(self, marker: str | None, etag: str | None) -> ideas.Snapshot | None:
        self.snapshots += 1
        return super().snapshot(marker, etag)


def test_no_read_while_retry_after_is_in_the_future(tmp_path: Path, record: Record) -> None:
    folder = tmp_path / "ideas"
    write_folder(folder, [row(1)])
    source = CountingSource(folder)
    clock = Clock()
    service = ideas.IdeasService(
        record, IdeasSettings(folder=folder), source, hooks=None, clock=clock
    )
    record.update_idea_source(source.key, retry_after=NOW + timedelta(minutes=5))
    service.poll()
    clock.now += timedelta(minutes=4)
    service.poll()
    assert source.snapshots == 0
    assert record.idea_source(source.key)["baseline"] is None  # type: ignore[index]
    clock.now += timedelta(minutes=2)
    service.poll()
    assert source.snapshots == 1
    assert record.idea_source(source.key)["baseline"] == 1  # type: ignore[index]


def _source(fake: FakeGitHub) -> ideas.GitHubIdeasSource:
    return ideas.GitHubIdeasSource(REPO, TOKEN, transport=fake.transport(), clock=lambda: NOW)


@pytest.mark.parametrize("status", [403, 429])
def test_an_http_date_retry_after_is_parsed(status: int) -> None:
    fake = FakeGitHub()
    fake.commit([row(1)])
    when = NOW + timedelta(minutes=7)
    fake.override = lambda r: httpx.Response(
        status, headers={"retry-after": format_datetime(when, usegmt=True)}
    )
    with pytest.raises(ideas.PollError) as info:
        _source(fake).snapshot(None, None)
    assert info.value.retry_at == when
    assert info.value.reason == "commit: rate limited"


def test_a_403_without_rate_limit_headers_is_a_plain_failure() -> None:
    fake = FakeGitHub()
    fake.commit([row(1)])
    fake.override = lambda r: httpx.Response(
        403, headers={"x-ratelimit-remaining": "41"}, text="Forbidden"
    )
    with pytest.raises(ideas.PollError) as info:
        _source(fake).snapshot(None, None)
    assert info.value.status == 403
    assert info.value.retry_at is None
    assert info.value.reason == "commit: not read"


def test_a_403_on_a_spec_without_rate_limit_headers_is_a_plain_failure() -> None:
    fake = FakeGitHub()
    fake.commit([row(1)])
    snap = _source(fake).snapshot(None, None)
    assert snap is not None
    fake.override = lambda r: httpx.Response(403) if r.url.path.endswith(".md") else None
    with pytest.raises(ideas.PollError) as info:
        snap.spec_text("throwaway/gadget-001.md")
    assert (info.value.status, info.value.retry_at) == (403, None)
    assert info.value.reason == "spec file: not read"
