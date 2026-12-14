"""M11 review nits: `<program> --version` runs in a fresh empty folder (never the run's
artifacts folder, which holds `git-held`), removed afterwards; and a killed invocation's
`outside` record (its removed entries) is kept in the artifacts folder."""

import json
import sys
from pathlib import Path

import pytest

from app_factory import outside_builder
from app_factory.errors import CapReachedError
from app_factory.outside_builder import OutsideBuilder
from outside_fakes import Harness, oc_text, settings_for, stand_in, write_page

SCRIPT = """#!{python}
import os, sys
with open("left-by-version", "w") as f:
    f.write("x")
with open({note!r}, "w") as f:
    f.write(os.getcwd())
print("1.2.3")
"""


def test_the_version_runs_in_a_fresh_folder(tmp_path: Path) -> None:
    note = tmp_path / "cwd.txt"
    program = tmp_path / "bin" / "opencode"
    program.parent.mkdir()
    program.write_text(SCRIPT.format(python=sys.executable, note=str(note)))
    program.chmod(0o755)
    h = Harness(settings_for(tmp_path, program))
    h.artifacts.mkdir(parents=True)
    assert outside_builder._version(program, "opencode", h.workspace) == "1.2.3"
    cwd = Path(note.read_text())
    assert cwd not in (h.artifacts, h.workspace)
    assert not cwd.exists()
    assert not (h.artifacts / "left-by-version").exists()


def test_a_killed_invocation_keeps_its_record(tmp_path: Path) -> None:
    plan = [[write_page(), ["write", ".dot", "x"], oc_text("working"), ["sleep", 600]]]
    fake = stand_in(tmp_path / "bin", plan)
    h = Harness(settings_for(tmp_path, fake.program))
    with pytest.raises(CapReachedError):
        OutsideBuilder("opencode", fake.program.resolve(), h.settings).build(
            h.request(room=lambda: (2.0, 1.50))
        )
    kept = sorted(h.artifacts.glob("outside-killed-*.json"))
    assert len(kept) == 1
    record = json.loads(kept[0].read_text())
    assert record["invocations"][0]["killed"] is True
    assert record["invocations"][0]["removed"]["dot_entries"] == [".dot"]
