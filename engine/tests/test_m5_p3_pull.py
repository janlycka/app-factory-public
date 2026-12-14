"""P3 (ADR-007 section 3): the first poll fixes the baseline and pulls nothing;
`FACTORY_IDEAS_SINCE` applies only when no baseline is stored; later polls write one row per
new `idea-NNN` above it (pulled, or skipped with a reason: not pending, folder, path, spec
404 three times); `wish-NNN` is ignored; a reused number with a new path is a new idea; open
misses force a re-read."""

from pathlib import Path
from typing import Any

from app_factory import ideas
from app_factory.config import IdeasSettings
from app_factory.record import Record
from ideas_fixtures import REPO, TOKEN, FakeGitHub, row, spec, write_folder


def _local(record: Record, folder: Path, **settings: Any) -> ideas.IdeasService:
    return ideas.IdeasService(
        record,
        IdeasSettings(folder=folder, **settings),
        ideas.LocalIdeasSource(folder),
        hooks=None,
    )


def _states(status: dict[str, Any]) -> dict[str, tuple[str, str | None]]:
    return {i["idea_id"]: (i["state"], i["skipped_reason"]) for i in status["ideas"]}


def test_first_poll_fixes_the_baseline_and_pulls_nothing(tmp_path: Path, record: Record) -> None:
    folder = tmp_path / "ideas"
    write_folder(folder, [row(3), row(12), row("wish-090")])
    service = _local(record, folder)
    status = service.poll()
    assert status["baseline"] == "idea-012"
    assert status["ideas"] == []
    assert status["last_error"] is None
    assert status["last_poll_at"] is not None
    assert record.events_after(0) == []


def test_later_polls_pull_new_ideas_once(tmp_path: Path, record: Record) -> None:
    folder = tmp_path / "ideas"
    write_folder(folder, [row(12)])
    service = _local(record, folder)
    service.poll()
    write_folder(folder, [row(12), row(13), row("wish-200")])
    status = service.poll()
    assert _states(status) == {"idea-013": ("pulled", None)}
    (item,) = status["ideas"]
    assert item["title"] == "Gadget idea-013"
    assert item["run_id"] is None
    assert item["received_at"]
    events = record.events_after(0)
    assert [(e.type, e.data) for e in events] == [
        ("idea_received", {"idea_id": "idea-013", "title": "Gadget idea-013"})
    ]
    write_folder(folder, [row(12), row(13), row(14)])
    status = service.poll()
    assert _states(status) == {"idea-013": ("pulled", None), "idea-014": ("pulled", None)}
    assert len(record.events_after(0)) == 2
    assert record.idea_text(ideas.LocalIdeasSource(folder).key, "idea-014").startswith("# Gadget")


def test_since_sets_the_baseline_only_when_none_is_stored(tmp_path: Path, record: Record) -> None:
    folder = tmp_path / "ideas"
    write_folder(folder, [row(10), row(11), row(12)])
    status = _local(record, folder, since=10).poll()
    assert status["baseline"] == "idea-010"
    assert set(_states(status)) == {"idea-011", "idea-012"}
    # a stored baseline wins over a new SINCE
    status = _local(record, folder, since=2).poll()
    assert status["baseline"] == "idea-010"
    assert set(_states(status)) == {"idea-011", "idea-012"}


def test_skipped_with_reasons(tmp_path: Path, record: Record) -> None:
    folder = tmp_path / "ideas"
    write_folder(folder, [row(1)])
    service = _local(record, folder, folders=("throwaway", "portfolio"))
    service.poll()
    rows = [
        row(1),
        row(2, status="in_progress"),
        row(3, folder="personal"),
        row(4, path="throwaway/README.md"),
        row(5, path="personal/gadget-005.md"),
        row(6, "fine"),
    ]
    write_folder(folder, rows)
    states = _states(service.poll())
    assert states["idea-002"] == ("skipped", "not pending")
    assert states["idea-003"] == ("skipped", "folder not allowed")
    assert states["idea-004"] == ("skipped", "spec file name is not allowed")
    assert states["idea-005"][0] == "skipped"
    assert states["idea-006"] == ("pulled", None)
    # a skipped idea is not listed again and sends no event
    assert [e.data["idea_id"] for e in record.events_after(0)] == ["idea-006"]


def test_reused_number_with_a_new_path_is_a_new_idea(tmp_path: Path, record: Record) -> None:
    folder = tmp_path / "ideas"
    write_folder(folder, [row(1)])
    service = _local(record, folder)
    service.poll()
    write_folder(folder, [row(1), row(2, "first")])
    service.poll()
    write_folder(folder, [row(1), row(2, "second")])
    status = service.poll()
    assert [i["idea_id"] for i in status["ideas"]] == ["idea-002", "idea-002"]
    assert len(record.events_after(0)) == 2


def test_spec_404_three_times_is_skipped_and_misses_force_a_reread(record: Record) -> None:
    fake = FakeGitHub()
    fake.commit([row(1)])
    source = ideas.GitHubIdeasSource(REPO, TOKEN, transport=fake.transport())
    service = ideas.IdeasService(record, IdeasSettings(repo=REPO), source, hooks=None)
    service.poll()
    fake.commit([row(1), row(2, "late")], {})  # the spec file is not there yet
    assert _states(service.poll()) == {}
    # unchanged repo: a 304 would read nothing, but the open miss forces a re-read
    fake.requests.clear()
    assert _states(service.poll()) == {}
    assert any(r.url.path.endswith("throwaway/late.md") for r in fake.requests)
    assert all("if-none-match" not in r.headers for r in fake.requests)
    assert _states(service.poll()) == {"idea-002": ("skipped", "spec file missing")}
    # no more misses: back to the ETag
    fake.requests.clear()
    service.poll()
    assert [r.url.path for r in fake.requests] == [f"/repos/{REPO}/commits/main"]


def test_a_spec_that_arrives_late_is_pulled(record: Record) -> None:
    fake = FakeGitHub()
    fake.commit([row(1)])
    source = ideas.GitHubIdeasSource(REPO, TOKEN, transport=fake.transport())
    service = ideas.IdeasService(record, IdeasSettings(repo=REPO), source, hooks=None)
    service.poll()
    fake.commit([row(1), row(2, "late")], {})
    service.poll()
    fake.commit([row(1), row(2, "late")], {"throwaway/late.md": spec("Late")})
    assert _states(service.poll()) == {"idea-002": ("pulled", None)}


def test_an_in_progress_row_does_not_stall_later_ones(tmp_path: Path, record: Record) -> None:
    folder = tmp_path / "ideas"
    write_folder(folder, [row(1)])
    service = _local(record, folder)
    service.poll()
    write_folder(folder, [row(1), row(2, status="in_progress"), row(3)])
    states = _states(service.poll())
    assert states == {"idea-002": ("skipped", "not pending"), "idea-003": ("pulled", None)}


def test_idea_text_is_cut(tmp_path: Path, record: Record) -> None:
    folder = tmp_path / "ideas"
    write_folder(folder, [row(1)])
    service = _local(record, folder)
    service.poll()
    write_folder(folder, [row(1), row(2, "long")], {"throwaway/long.md": "x" * 30_000})
    service.poll()
    key = ideas.LocalIdeasSource(folder).key
    assert len(record.idea_text(key, "idea-002")) == ideas.MAX_IDEA_CHARS
