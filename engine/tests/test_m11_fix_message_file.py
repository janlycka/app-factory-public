"""F3 (M11 fixes after live check L1): OpenCode's message goes in a file, not on argv
(where any process could read it in `/proc/<pid>/cmdline`). During the invocation the file
holds the whole message, is mode 0600 and lies in the run's artifacts folder, outside the
workspace; after the invocation, also a killed one, it is gone; no argument holds the
message."""

import os
from pathlib import Path

import pytest

from app_factory import outside_builder
from app_factory.errors import CapReachedError
from app_factory.outside_builder import OutsideBuilder
from outside_fakes import (
    Harness,
    cc_result,
    kill_all,
    oc_success,
    settings_for,
    stand_in,
    write_page,
)


def test_the_message_is_a_0600_file_outside_the_workspace(tmp_path: Path) -> None:
    fake = stand_in(tmp_path / "bin", [oc_success()])
    h = Harness(settings_for(tmp_path, fake.program))
    req = h.request()
    expected = outside_builder.message(req)
    OutsideBuilder("opencode", fake.program.resolve(), h.settings).build(req)
    seen = fake.inv(0)
    path = Path(seen["message_file"])
    assert path == (h.artifacts / outside_builder.MESSAGE_FILE).resolve()
    assert not path.is_relative_to(h.workspace.resolve())
    assert seen["message_mode"] == 0o600
    assert seen["message"] == expected
    assert not any(outside_builder.INTRO in a for a in seen["argv"])
    assert seen["argv"][-1] == outside_builder.FILE_PROMPT
    assert not path.exists()  # removed after the invocation


def test_the_file_is_0600_whatever_the_umask(tmp_path: Path) -> None:
    old = os.umask(0)
    try:
        fake = stand_in(tmp_path / "bin", [oc_success()])
        h = Harness(settings_for(tmp_path, fake.program))
        OutsideBuilder("opencode", fake.program.resolve(), h.settings).build(h.request())
    finally:
        os.umask(old)
    assert fake.inv(0)["message_mode"] == 0o600


def test_a_leftover_file_is_replaced_not_followed(tmp_path: Path) -> None:
    fake = stand_in(tmp_path / "bin", [oc_success()])
    h = Harness(settings_for(tmp_path, fake.program))
    h.artifacts.mkdir(parents=True, exist_ok=True)
    target = tmp_path / "elsewhere.txt"
    target.write_text("keep", encoding="utf-8")
    (h.artifacts / outside_builder.MESSAGE_FILE).symlink_to(target)
    OutsideBuilder("opencode", fake.program.resolve(), h.settings).build(h.request())
    assert target.read_text(encoding="utf-8") == "keep"
    assert fake.inv(0)["message"].startswith(outside_builder.INTRO)
    assert not _lexists(h.artifacts / outside_builder.MESSAGE_FILE)


def _lexists(path: Path) -> bool:
    return os.path.lexists(path)


def test_the_file_is_removed_when_the_invocation_is_killed(tmp_path: Path) -> None:
    fake = stand_in(tmp_path / "bin", [[["sleep", 600]]])
    h = Harness(settings_for(tmp_path, fake.program))
    req = h.request(room=lambda: (1.0, 1.50))
    try:
        with pytest.raises(CapReachedError):
            OutsideBuilder("opencode", fake.program.resolve(), h.settings).build(req)
    finally:
        if fake.count:
            kill_all([fake.inv(0)["pid"]])
    seen = fake.inv(0)
    assert seen["message_mode"] == 0o600
    assert not _lexists(Path(seen["message_file"]))


def test_claude_code_still_reads_stdin_and_gets_no_file(tmp_path: Path) -> None:
    fake = stand_in(tmp_path / "bin", [[write_page(), cc_result("done")]], kind="claude-code")
    h = Harness(settings_for(tmp_path, fake.program))
    OutsideBuilder("claude-code", fake.program.resolve(), h.settings).build(h.request())
    seen = fake.inv(0)
    assert "--file" not in seen["argv"] and seen["message_file"] is None
    assert not _lexists(h.artifacts / outside_builder.MESSAGE_FILE)
