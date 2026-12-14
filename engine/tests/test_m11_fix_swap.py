"""M11 review fix 3: the after-check never follows a folder swapped for a link.

A process that outlived the invocation can swap a subfolder for a symlink between the
check's `lstat` and its listing. The walk holds each folder open (`O_NOFOLLOW`) and lists
and removes through that handle, so it never lists or removes anything outside the
workspace. The swap is made at the moment the walk lists the subfolder."""

import os
from pathlib import Path
from typing import Any

import pytest

from app_factory import outside_builder


def _names(arg: Any) -> str:
    if isinstance(arg, int):
        return os.readlink(f"/proc/self/fd/{arg}")
    return os.fspath(arg)


def test_a_folder_swapped_for_a_link_during_the_walk_is_not_followed(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    ws = tmp_path / "ws"
    (ws / "sub").mkdir(parents=True)
    (ws / "sub" / ".mine").write_text("in the workspace")
    elsewhere = tmp_path / "elsewhere"
    elsewhere.mkdir()
    (elsewhere / ".secret").write_text("not the workspace's")
    real = os.scandir
    swapped: list[bool] = []

    def scandir(arg: Any = ".") -> Any:
        if not swapped and _names(arg).endswith("/ws/sub"):
            os.rename(ws / "sub", ws / "sub-moved")
            os.symlink(elsewhere, ws / "sub")
            swapped.append(True)
        return real(arg)

    monkeypatch.setattr(os, "scandir", scandir)
    outside_builder.check_workspace(ws, "after")
    monkeypatch.setattr(os, "scandir", real)
    assert swapped
    assert (elsewhere / ".secret").read_text() == "not the workspace's"
    assert not (ws / "sub-moved" / ".mine").exists()  # removed through the held folder
