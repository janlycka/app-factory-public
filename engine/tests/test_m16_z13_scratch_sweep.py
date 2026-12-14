"""Close-out N8: the `sandbox-*` scratch folders an engine killed mid-command left in a
run's artifacts folder are removed when that run's checks start (probe or full run);
links are removed, not followed; nothing else in the folder is touched."""

from pathlib import Path

import pytest

from app_factory.flutter_checks import LiveFlutterKit
from flutter_fakes import make_machine


@pytest.mark.parametrize("only", ["criteria", None])
def test_leftover_scratch_folders_are_swept_at_the_start_of_the_checks(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, only: str | None
) -> None:
    m = make_machine(tmp_path, monkeypatch, tool={"test:criteria": {"pass": "all"}})
    m.artifacts.mkdir(parents=True, exist_ok=True)
    left = m.artifacts / "sandbox-k1ll3d"
    (left / "flutter_tools_gradle" / "src").mkdir(parents=True)
    (left / "flutter_tools_gradle" / "src" / "Plugin.kt").write_text("// copy\n")
    (left / "pub_x-1.0.0").mkdir()
    (left / "pub_x-1.0.0").chmod(0o500)  # read-only, as a copy can be
    outside = tmp_path / "outside"
    outside.mkdir()
    (outside / "keep.txt").write_text("keep\n")
    (m.artifacts / "sandbox-link").symlink_to(outside)
    (m.artifacts / "red-first").mkdir()
    (m.artifacts / "factory_criteria_test.dart").write_text("// kept\n")
    LiveFlutterKit(m.settings).check(m.request(only=only))
    assert not list(m.artifacts.glob("sandbox-*"))
    assert (outside / "keep.txt").read_text() == "keep\n"
    assert (m.artifacts / "red-first").is_dir()
    assert (m.artifacts / "factory_criteria_test.dart").is_file()
