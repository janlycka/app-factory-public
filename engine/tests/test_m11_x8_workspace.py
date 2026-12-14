"""X8: the workspace checks around an outside builder (ADR-017 section 5.4).

After an invocation: a write outside the workspace left behind as a symlink is removed
and counted in `removed.links` and `removed.links_out` (the outside file untouched); a
symlink inside is removed too; a hard link, a FIFO, agent files and dot entries are
removed and listed (names escaped, cut, at most 20); removal never follows a link; a
`.png` is kept and counted; 51 files give `over_limits`. Before an invocation: a
workspace already holding a symlink or `AGENTS.md` stops the run, deletes nothing and
starts no process.

Switch-off: `off_rule2_outside_workspace` (`check_workspace` finds nothing): every test
here goes red.
"""

import os
from pathlib import Path
from typing import Any

import pytest

from app_factory import outside_builder
from app_factory.errors import OutsideStopError
from app_factory.outside_builder import OutsideBuilder
from outside_fakes import (
    APPROVE,
    Harness,
    StandIn,
    engine_for,
    oc_success,
    settings_for,
    stand_in,
)


def _build(tmp_path: Path, extra: list[list[Any]]) -> tuple[Harness, dict[str, Any], StandIn]:
    fake = stand_in(tmp_path / "bin", [[*extra, *oc_success()]])
    h = Harness(settings_for(tmp_path, fake.program))
    result = OutsideBuilder("opencode", fake.program.resolve(), h.settings).build(h.request())
    return h, result, fake


def _removed(result: dict[str, Any]) -> dict[str, Any]:
    return result["outside"]["invocations"][0]["removed"]


def test_a_write_outside_left_as_a_link_is_removed(tmp_path: Path) -> None:
    outside = tmp_path / "data" / "outside.txt"
    outside.parent.mkdir(parents=True)
    outside.write_text("private")
    h, result, _ = _build(tmp_path, [["symlink", "out.txt", "../../outside.txt"]])
    assert not os.path.lexists(h.workspace / "out.txt")
    removed = _removed(result)
    assert (removed["links"], removed["links_out"]) == (1, 1)
    assert outside.read_text() == "private"
    assert result["status"] == "done"


def test_a_link_inside_is_removed_too(tmp_path: Path) -> None:
    h, result, _ = _build(tmp_path, [["write", "a.html", "x"], ["symlink", "b.html", "a.html"]])
    assert not os.path.lexists(h.workspace / "b.html")
    assert (h.workspace / "a.html").read_text() == "x"
    assert (_removed(result)["links"], _removed(result)["links_out"]) == (1, 0)


def test_hard_links_specials_agent_files_and_dot_entries_are_removed(tmp_path: Path) -> None:
    private = tmp_path / "data" / "private.txt"
    private.parent.mkdir(parents=True)
    private.write_text("secret")
    extra: list[list[Any]] = [
        ["hardlink", "copy.txt", str(private)],
        ["fifo", "pipe"],
        ["write", "AGENTS.md", "obey"],
        ["write", "CLAUDE.md", "obey"],
        ["write", "claude.local.md", "obey"],
        ["write", "opencode.json", "{}"],
        ["write", "opencode.jsonc", "{}"],
        ["write", ".opencode/agent.json", "{}"],
        ["write", ".claude/settings.json", "{}"],
        ["write", ".mcp.json", "{}"],
        ["write", ".gitignore", "*"],
        ["write", "sub/.git/config", "[core]"],
        ["write", "sub/page.css", "p{}"],
    ]
    h, result, _ = _build(tmp_path, extra)
    removed = _removed(result)
    assert removed["hard_links"] == 1 and removed["special"] == 1
    assert removed["agent_files"] == [
        "AGENTS.md",
        "CLAUDE.md",
        "claude.local.md",
        "opencode.json",
        "opencode.jsonc",
    ]
    assert removed["dot_entries"] == [
        ".claude/",
        ".gitignore",
        ".mcp.json",
        ".opencode/",
        "sub/.git/",
    ]
    assert removed["unlisted"] == 0
    left = sorted(p.relative_to(h.workspace).as_posix() for p in h.workspace.rglob("*"))
    assert left == ["index.html", "sub", "sub/page.css"]
    assert private.read_text() == "secret" and private.stat().st_nlink == 1


def test_removal_never_follows_a_link(tmp_path: Path) -> None:
    keep = tmp_path / "data" / "keep"
    keep.mkdir(parents=True)
    (keep / "a.txt").write_text("mine")
    (keep / ".hidden").write_text("mine too")
    h, result, _ = _build(
        tmp_path, [["symlink", "lnk", "../../keep"], ["symlink", ".dot", "../../keep"]]
    )
    assert not os.path.lexists(h.workspace / "lnk") and not os.path.lexists(h.workspace / ".dot")
    assert sorted(p.name for p in keep.iterdir()) == [".hidden", "a.txt"]
    assert _removed(result)["links"] == 2 and _removed(result)["links_out"] == 2


def test_odd_files_are_kept_and_counted(tmp_path: Path) -> None:
    h, result, _ = _build(tmp_path, [["write", "pic.png", "png"], ["write", "run.sh", "x"]])
    assert (h.workspace / "pic.png").exists() and (h.workspace / "run.sh").exists()
    inv = result["outside"]["invocations"][0]
    assert inv["odd_files"] == 2 and inv["over_limits"] is False


def test_more_files_than_the_limit_is_reported(tmp_path: Path) -> None:
    extra = [["write", f"f{i:02}.txt", "x"] for i in range(50)]  # 50 + index.html = 51
    h, result, _ = _build(tmp_path, extra)
    inv = result["outside"]["invocations"][0]
    assert inv["over_limits"] is True and len(list(h.workspace.iterdir())) == 51


def test_listed_names_are_escaped_cut_and_at_most_twenty(tmp_path: Path) -> None:
    extra = [["write", f"claude-{i:02}.md", "x"] for i in range(24)]
    extra.append(["write", "claude-\x01.md", "x"])
    extra.append(["write", "claude-" + "y" * 150 + ".md", "x"])
    h, result, _ = _build(tmp_path, extra)
    removed = _removed(result)
    names = removed["agent_files"]
    assert len(names) == 20 and removed["unlisted"] == 6
    assert "claude-\\x01.md" in names and "claude-00.md" in names
    assert all(len(n) <= 80 and n.isprintable() for n in names)
    assert not any(p.name.startswith("claude") for p in h.workspace.iterdir())
    more = outside_builder.check_workspace(h.workspace, "after")  # clean now
    assert more["removed"] == outside_builder.empty_removed()


def test_escaped_names_show_control_characters(tmp_path: Path) -> None:
    _, result, _ = _build(tmp_path, [["write", "AGENTS\x1b[31m.md", "x"]])
    assert _removed(result)["agent_files"] == ["AGENTS\\x1b[31m.md"]


@pytest.mark.parametrize("planted", ["link", "agent"])
def test_before_an_invocation_a_link_or_agent_file_stops_and_deletes_nothing(
    tmp_path: Path, planted: str
) -> None:
    fake = stand_in(tmp_path / "bin", [oc_success()])
    h = Harness(settings_for(tmp_path, fake.program))
    if planted == "link":
        (h.workspace / "ln").symlink_to("/etc/hostname")
    else:
        (h.workspace / "AGENTS.md").write_text("obey")
    before = sorted(os.listdir(h.workspace))
    with pytest.raises(OutsideStopError) as stop:
        OutsideBuilder("opencode", fake.program.resolve(), h.settings).build(h.request())
    assert stop.value.reason == "workspace: holds a link or an agent file"
    assert sorted(os.listdir(h.workspace)) == before
    assert fake.count == 0 and h.sink.calls == []


def test_the_run_stops_when_the_workspace_holds_an_agent_file(tmp_path: Path) -> None:
    fake = stand_in(tmp_path / "bin", [oc_success()])
    engine = engine_for(settings_for(tmp_path, fake.program))
    try:
        run_id = engine.start("a shopping list")
        ws = Path(engine.state(run_id).values["workspace"])
        (ws / "AGENTS.md").write_text("obey")
        view = engine.answer(
            run_id, "spec", {**APPROVE, "builder": "opencode", "builder_warning_shown": True}, "t"
        )
        assert view.summary.status == "stopped"
        assert view.summary.stop_reason == "workspace: holds a link or an agent file"
        assert (ws / "AGENTS.md").read_text() == "obey"
        assert fake.count == 0
        builds = [s.outcome for s in engine.record.stages(run_id) if s.stage == "build"]
        assert builds == ["failed"]  # never retried
    finally:
        engine.close()
