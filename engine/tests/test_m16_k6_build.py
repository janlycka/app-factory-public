"""K6: the build (ADR-019 section 7.1). The argv is `build apk --debug --no-pub
--target-platform=android-x64`; exit 0 with the APK passes and records its sha256 and
size; no APK, an APK that is a link, or one outside the workspace fails; an Android plugin
(name or version) that `ready.json` does not list as warmed fails with `needs a download`
before the build starts, whatever Gradle would print."""

import hashlib
from pathlib import Path
from typing import Any

import pytest

from app_factory.flutter_checks import BUILD, LiveFlutterKit
from flutter_fakes import WARM_PLUGIN, item, make_machine


def _full(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, tool: dict[str, Any]
) -> tuple[dict[str, Any], Any]:
    m = make_machine(tmp_path, monkeypatch, tool=tool)
    return LiveFlutterKit(m.settings).check(m.request(only=None)), m


def test_the_build_argv_and_the_apk_facts(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    result, m = _full(tmp_path, monkeypatch, {"test:criteria": {"pass": "all"}})
    call = next(c for c in m.tool_calls() if c["key"] == "build")
    assert call["argv"][call["argv"].index("--suppress-analytics") + 1 :] == list(BUILD)
    assert list(BUILD) == ["build", "apk", "--debug", "--no-pub", "--target-platform=android-x64"]
    keys = m.commands()
    assert keys[keys.index("build") - 1] == "pub get --offline"
    assert item(result, "flutter-build-debug")["passed"] is True
    data = (m.ws / "build/app/outputs/flutter-apk/app-debug.apk").read_bytes()
    assert result["apk"] == {"sha256": hashlib.sha256(data).hexdigest(), "bytes": len(data)}


def test_exit_0_without_an_apk_fails(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    result, _m = _full(tmp_path, monkeypatch, {"build": {"apk": "none"}})
    assert item(result, "flutter-build-debug") == {
        "name": "flutter-build-debug",
        "passed": False,
        "detail": "failed",
        "seconds": item(result, "flutter-build-debug")["seconds"],
    }
    assert item(result, "emulator-run")["detail"] == "skipped"
    assert "apk" not in result


def test_an_apk_that_is_a_link_out_of_the_workspace_fails(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    result, _m = _full(
        tmp_path, monkeypatch, {"build": {"apk": "link", "outside": str(tmp_path / "outside.apk")}}
    )
    assert item(result, "flutter-build-debug")["passed"] is False
    assert item(result, "emulator-run")["detail"] == "skipped"


def test_an_apk_under_a_linked_folder_outside_fails(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    outside = tmp_path / "elsewhere"
    (outside / "app/outputs/flutter-apk").mkdir(parents=True)
    (outside / "app/outputs/flutter-apk/app-debug.apk").write_bytes(b"APK")
    tool = {"build": {"apk": "none", "ops": [["symlink", "build", str(outside)]]}}
    result, _m = _full(tmp_path, monkeypatch, tool)
    assert item(result, "flutter-build-debug")["passed"] is False


def test_a_failing_build_fails(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    result, _m = _full(tmp_path, monkeypatch, {"build": {"rc": 1, "apk": "none"}})
    assert item(result, "flutter-build-debug")["detail"] == "failed"
    assert item(result, "emulator-run")["detail"] == "skipped"


@pytest.mark.parametrize("plugin", [("url_launcher_android", "6.3.0"), (WARM_PLUGIN[0], "9.9.9")])
def test_an_unwarmed_android_plugin_needs_a_download_and_no_build_starts(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, plugin: tuple[str, str]
) -> None:
    m = make_machine(tmp_path, monkeypatch)
    name, version = plugin
    pkg = m.fh / "home/.pub-cache/hosted/pub.dev" / f"{name}-{version}"
    pkg.mkdir(parents=True, exist_ok=True)
    m.set_tool(
        {
            "plugins": [{"name": name, "path": str(pkg), "dependencies": []}],
            "build": {
                "stdout": 'Cannot invoke "java.util.List.get(int)" because "path" is null',
                "rc": 1,
            },
        }
    )
    result = LiveFlutterKit(m.settings).check(m.request(only=None))
    assert item(result, "flutter-build-debug")["detail"] == "needs a download"
    assert "build" not in m.commands()
    assert item(result, "emulator-run")["detail"] == "skipped"


def test_a_warmed_plugin_builds(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    m = make_machine(tmp_path, monkeypatch)
    pkg = m.fh / "home/.pub-cache/hosted/pub.dev" / f"{WARM_PLUGIN[0]}-{WARM_PLUGIN[1]}"
    m.set_tool({"plugins": [{"name": WARM_PLUGIN[0], "path": str(pkg), "dependencies": []}]})
    result = LiveFlutterKit(m.settings).check(m.request(only=None))
    assert item(result, "flutter-build-debug")["passed"] is True
    assert "build" in m.commands()
