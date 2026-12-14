"""W7: workspace checks for Flutter (ADR-019 section 9.2;
`check_workspace(ws, phase, "flutter-android")`). The engine-made entries are kept before
and after; inside them a symlink, a hard link or a FIFO is still refused before and removed
after, while names and extensions there are not judged; `flutter_test_config.dart`,
`dart_test.yaml`, `pubspec_overrides.yaml` (any depth) and an `analysis_options.yaml`
below the top are refused before and removed after, and listed; the top
`analysis_options.yaml` is kept; a `.claude/` folder is removed as for `web-small`;
Flutter's extension list and limits apply, generated paths not counted; `web-small`
behaves as before."""

import os
from pathlib import Path

import pytest

from app_factory import flutter_target, outside_builder
from app_factory.errors import OutsideStopError
from app_factory.plugs import ScriptedFlutterKit

PHONE = "flutter-android"
REGISTRANT = "android/app/src/main/java/io/flutter/plugins/GeneratedPluginRegistrant.java"


def _skeleton(tmp_path: Path) -> Path:
    ws = tmp_path / "ws"
    ws.mkdir()
    ScriptedFlutterKit().prepare(ws, None)  # type: ignore[arg-type]
    for rel in (
        ".dart_tool/package_config.json",
        "build/app/outputs/app.apk",
        "android/.gradle/x.bin",
        "android/build/reports/problems/problems-report.html",
        REGISTRANT,
    ):
        (ws / rel).parent.mkdir(parents=True, exist_ok=True)
        (ws / rel).write_text("x")
    for rel in (".flutter-plugins-dependencies", "android/local.properties"):
        (ws / rel).write_text("x")
    (ws / "android" / ".kotlin").mkdir(parents=True, exist_ok=True)
    return ws


def _all(ws: Path) -> set[str]:
    out = set()
    for here, dirs, names in os.walk(ws):
        for n in [*dirs, *names]:
            out.add((Path(here) / n).relative_to(ws).as_posix())
    return out


def test_the_engine_made_entries_are_kept(tmp_path: Path) -> None:
    ws = _skeleton(tmp_path)
    names = _all(ws)
    before = outside_builder.check_workspace(ws, "before", PHONE)
    after = outside_builder.check_workspace(ws, "after", PHONE)
    assert _all(ws) == names
    for result in (before, after):
        removed = result["removed"]
        assert removed["dot_entries"] == [] and removed["forbidden"] == []
        assert removed["links"] == removed["special"] == removed["hard_links"] == 0
    for rel in flutter_target.ENGINE_MADE:
        assert rel in names, rel
    assert (ws / "analysis_options.yaml").is_file()


def test_inside_engine_made_folders_only_links_and_specials_count(tmp_path: Path) -> None:
    ws = _skeleton(tmp_path)
    # names and extensions are not judged there
    (ws / "build" / "CLAUDE.md").write_text("x")
    (ws / "build" / ".hidden").write_text("x")
    (ws / "build" / "flutter_test_config.dart").write_text("x")
    (ws / ".dart_tool" / "odd.bin").write_text("x")
    outside_builder.check_workspace(ws, "before", PHONE)
    after = outside_builder.check_workspace(ws, "after", PHONE)
    assert (ws / "build" / "CLAUDE.md").exists() and (ws / "build" / ".hidden").exists()
    assert after["odd_files"] == 0
    # a symlink, a hard link, a FIFO are still refused and removed
    secret = tmp_path / "secret.txt"
    secret.write_text("s")
    for make in (
        lambda: os.symlink(secret, ws / "build" / "link"),
        lambda: os.link(secret, ws / ".dart_tool" / "hard"),
        lambda: os.mkfifo(ws / "android" / ".gradle" / "fifo"),
    ):
        make()
        with pytest.raises(OutsideStopError):
            outside_builder.check_workspace(ws, "before", PHONE)
        r = outside_builder.check_workspace(ws, "after", PHONE)["removed"]
        assert r["links"] + r["hard_links"] + r["special"] == 1
        assert outside_builder.check_workspace(ws, "before", PHONE)["removed"]["links"] == 0
    assert secret.read_text() == "s"


def test_old_flutter_plugins_file_is_refused_and_removed(tmp_path: Path) -> None:
    ws = _skeleton(tmp_path)
    old = ws / ".flutter-plugins"
    old.write_text("x")
    with pytest.raises(OutsideStopError):
        outside_builder.check_workspace(ws, "before", PHONE)
    assert old.is_file()
    after = outside_builder.check_workspace(ws, "after", PHONE)
    assert after["removed"]["dot_entries"] == [".flutter-plugins"]
    assert not old.exists()


@pytest.mark.parametrize(
    "rel",
    [
        "test/flutter_test_config.dart",
        "flutter_test_config.dart",
        "lib/deep/flutter_test_config.dart",
        "dart_test.yaml",
        "test/dart_test.yaml",
        "pubspec_overrides.yaml",
        "packages/x/pubspec_overrides.yaml",
        "lib/analysis_options.yaml",
        "test/analysis_options.yaml",
    ],
)
def test_forbidden_flutter_files_are_refused_and_removed(tmp_path: Path, rel: str) -> None:
    ws = _skeleton(tmp_path)
    (ws / rel).parent.mkdir(parents=True, exist_ok=True)
    (ws / rel).write_text("x")
    with pytest.raises(OutsideStopError):
        outside_builder.check_workspace(ws, "before", PHONE)
    assert (ws / rel).exists()  # before: nothing deleted
    after = outside_builder.check_workspace(ws, "after", PHONE)
    assert not (ws / rel).exists()
    assert after["removed"]["forbidden"] == [rel]
    assert (ws / "analysis_options.yaml").is_file()


def test_a_claude_folder_is_removed_as_for_the_web(tmp_path: Path) -> None:
    ws = _skeleton(tmp_path)
    (ws / ".claude").mkdir()
    (ws / ".claude" / "settings.json").write_text("{}")
    (ws / "AGENTS.md").write_text("obey")
    with pytest.raises(OutsideStopError):
        outside_builder.check_workspace(ws, "before", PHONE)
    after = outside_builder.check_workspace(ws, "after", PHONE)
    assert after["removed"]["dot_entries"] == [".claude/"]
    assert after["removed"]["agent_files"] == ["AGENTS.md"]
    assert not (ws / ".claude").exists()


def test_flutter_extensions_and_limits(tmp_path: Path) -> None:
    ws = _skeleton(tmp_path)
    for name in ("a.dart", "b.kts", "c.gradle", "d.properties", "e.kt", "f.java", "g.pro", "h.xml"):
        (ws / "lib" / name).write_text("x")
    (ws / "lib" / "odd.html").write_text("x")
    r = outside_builder.check_workspace(ws, "after", PHONE)
    assert r["odd_files"] == 1 and r["over_limits"] is False
    # generated paths are not counted
    big = ws / "android" / "build" / "many"
    big.mkdir(parents=True)
    for i in range(450):
        (big / f"f{i}.txt").write_text("x")
    assert outside_builder.check_workspace(ws, "after", PHONE)["over_limits"] is False
    for i in range(400):
        (ws / "lib" / f"w{i}.dart").write_text("x")
    assert outside_builder.check_workspace(ws, "after", PHONE)["over_limits"] is True


@pytest.mark.parametrize("name", ["gradle/wrapper/gradle-wrapper.jar", "gradlew.bat", "gradlew"])
def test_gradle_wrapper_files_are_allowed(tmp_path: Path, name: str) -> None:
    wrapper = tmp_path / "android" / name
    wrapper.parent.mkdir(parents=True, exist_ok=True)
    wrapper.write_text("wrapper")
    assert outside_builder.check_workspace(tmp_path, "after", PHONE)["odd_files"] == 0


def test_gradlew_is_an_allowed_name_not_an_extension() -> None:
    assert "gradlew" in flutter_target.NAMES
    assert all(e.startswith(".") for e in flutter_target.EXTENSIONS)


def test_web_small_behaves_as_before(tmp_path: Path) -> None:
    ws = _skeleton(tmp_path)
    with pytest.raises(OutsideStopError):
        outside_builder.check_workspace(ws, "before")
    after = outside_builder.check_workspace(ws, "after", "web-small")
    assert ".gitignore" in after["removed"]["dot_entries"]
    assert ".dart_tool/" in after["removed"]["dot_entries"]
    assert "forbidden" not in after["removed"]
    assert not (ws / ".gitignore").exists()


def test_the_hashes_skip_generated_paths(tmp_path: Path) -> None:
    ws = _skeleton(tmp_path)
    hashes = outside_builder._hashes(ws, PHONE)
    assert "lib/main.dart" in hashes and "pubspec.yaml" in hashes
    assert not [p for p in hashes if p.startswith(("build/", ".dart_tool/", "android/.gradle/"))]
    assert "android/build/reports/problems/problems-report.html" not in hashes
    assert REGISTRANT not in hashes
    assert ".metadata" not in hashes
    assert "build/app/outputs/app.apk" in outside_builder._hashes(ws)
