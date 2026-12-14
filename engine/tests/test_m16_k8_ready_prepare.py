"""K8: the kit's `ready` and `prepare` (ADR-019 sections 4.1, 4.3, 6.1). Each missing item
gives its fixed words, in order, and `ready` starts no Flutter process; a factory Flutter
folder or an Android SDK that breaks the path rules is refused; `prepare` runs `create`
with the exact flags in the sandbox, removes exactly the four entries, keeps
`material_ui`, writes the template `lib/main.dart`, and does nothing when `pubspec.yaml`
exists."""

import json
import shutil
from pathlib import Path

import pytest

from app_factory import config, flutter_env, flutter_target
from app_factory.errors import FlutterStopError
from app_factory.flutter_checks import CREATE, LiveFlutterKit
from flutter_fakes import make_machine

ALL = [
    flutter_env.MISSING_SANDBOX,
    flutter_env.MISSING_COPY,
    flutter_env.MISSING_ANDROID,
    flutter_env.MISSING_AVD,
    flutter_env.MISSING_KVM,
]


def test_a_ready_machine_misses_nothing_and_runs_no_flutter(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    m = make_machine(tmp_path, monkeypatch)
    assert LiveFlutterKit().ready(m.settings) == []
    assert m.tool_calls() == []
    # the sandbox item asked bwrap once, with the fixed probe only
    assert [c["argv"] for c in m.bwrap_calls()] == [["--ro-bind", "/", "/", "true"]]


def test_no_bwrap(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    m = make_machine(tmp_path, monkeypatch)
    monkeypatch.setenv("PATH", str(tmp_path / "nowhere"))
    monkeypatch.setattr(flutter_env, "BWRAP_FALLBACK", tmp_path / "no-bwrap")
    assert flutter_env.ready(m.settings) == [flutter_env.MISSING_SANDBOX]
    assert m.tool_calls() == []


def test_no_sdk_copy(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    m = make_machine(tmp_path, monkeypatch)
    shutil.rmtree(m.sdk)
    assert flutter_env.ready(m.settings) == [flutter_env.MISSING_COPY]


def test_a_framework_version_other_than_ready_json(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    m = make_machine(tmp_path, monkeypatch)
    (m.sdk / flutter_env.VERSION_FILE).write_text(json.dumps({"frameworkVersion": "3.51.0"}))
    assert flutter_env.ready(m.settings) == [flutter_env.MISSING_COPY]
    (m.sdk / flutter_env.VERSION_FILE).write_text(json.dumps({"frameworkVersion": "3.50.1"}))
    (m.fh / "ready.json").unlink()
    assert flutter_env.ready(m.settings) == [flutter_env.MISSING_COPY]


def test_a_tool_package_config_naming_another_cache(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    m = make_machine(tmp_path, monkeypatch)
    config_path = m.sdk / flutter_env.TOOL_PACKAGES
    data = json.loads(config_path.read_text())
    data["packages"].append(
        {"name": "meta", "rootUri": "file:///home/someone/.pub-cache/hosted/pub.dev/meta-1.0.0"}
    )
    config_path.write_text(json.dumps(data))
    assert flutter_env.ready(m.settings) == [flutter_env.MISSING_COPY]
    config_path.write_text(json.dumps({"configVersion": 2, "packages": []}))
    assert flutter_env.ready(m.settings) == [flutter_env.MISSING_COPY]


def test_no_android_sdk(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    m = make_machine(tmp_path, monkeypatch)
    (m.android / "emulator" / "emulator").unlink()
    assert flutter_env.ready(m.settings) == [flutter_env.MISSING_ANDROID]
    shutil.rmtree(m.android)
    assert flutter_env.ready(m.settings) == [flutter_env.MISSING_ANDROID]


def test_the_android_sdk_is_found_in_order(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    m = make_machine(tmp_path, monkeypatch)
    import dataclasses

    plain = dataclasses.replace(m.settings, android_home=None)
    monkeypatch.setenv("ANDROID_HOME", str(tmp_path / "a"))
    monkeypatch.setenv("ANDROID_SDK_ROOT", str(tmp_path / "b"))
    assert flutter_env.android_sdk(m.settings) == m.android
    assert flutter_env.android_sdk(plain) == tmp_path / "a"
    monkeypatch.delenv("ANDROID_HOME")
    assert flutter_env.android_sdk(plain) == tmp_path / "b"
    monkeypatch.delenv("ANDROID_SDK_ROOT")
    monkeypatch.setenv("HOME", str(tmp_path / "h"))
    assert flutter_env.android_sdk(plain) == tmp_path / "h" / "Android" / "Sdk"


def test_no_avd(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    m = make_machine(tmp_path, monkeypatch)
    (tmp_path / "avd" / "factory-test.ini").unlink()
    assert flutter_env.ready(m.settings) == [flutter_env.MISSING_AVD]


def test_no_kvm(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    m = make_machine(tmp_path, monkeypatch)
    monkeypatch.setattr(flutter_env, "KVM", tmp_path / "no-kvm")
    assert flutter_env.ready(m.settings) == [flutter_env.MISSING_KVM]
    kvm = tmp_path / "ro-kvm"
    kvm.write_text("")
    kvm.chmod(0o444)
    monkeypatch.setattr(flutter_env, "KVM", kvm)
    assert flutter_env.ready(m.settings) == [flutter_env.MISSING_KVM]


def test_every_item_missing_in_order(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    m = make_machine(tmp_path, monkeypatch)
    monkeypatch.setenv("PATH", str(tmp_path / "nowhere"))
    monkeypatch.setattr(flutter_env, "BWRAP_FALLBACK", tmp_path / "no-bwrap")
    shutil.rmtree(m.sdk)
    shutil.rmtree(m.android)
    (tmp_path / "avd" / "factory-test.ini").unlink()
    monkeypatch.setattr(flutter_env, "KVM", tmp_path / "no-kvm")
    assert flutter_env.ready(m.settings) == ALL
    assert m.tool_calls() == []


# --- the path rules (section 4.1) ---


def _rules_cases(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> dict[str, Path]:
    home = tmp_path / "home"
    home.mkdir()
    monkeypatch.setenv("HOME", str(home))
    data = tmp_path / "data"
    return {
        "root": Path("/"),
        "inside workspaces": data / "workspaces" / "fh",
        "equal to data": data,
        "containing data": tmp_path,
        "containing the repository": config.REPO_ROOT.parent,
        "equal to the repository": config.REPO_ROOT,
        "equal to HOME": home,
    }


CASES = [
    "root",
    "inside workspaces",
    "equal to data",
    "containing data",
    "containing the repository",
    "equal to the repository",
    "equal to HOME",
]


@pytest.mark.parametrize("case", CASES)
def test_a_flutter_home_breaking_the_path_rules_is_refused(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, case: str
) -> None:
    m = make_machine(tmp_path / "m", monkeypatch)
    path = _rules_cases(tmp_path, monkeypatch)[case]
    import dataclasses

    settings = dataclasses.replace(
        m.settings, data_dir=tmp_path / "data", workspaces_dir=tmp_path / "data" / "workspaces"
    )
    assert flutter_env.path_refusal(path, settings) is not None
    if path != Path("/") and path not in (config.REPO_ROOT, config.REPO_ROOT.parent):
        # the same folder made a complete copy: still refused by the ready check
        shutil.copytree(m.fh, path, dirs_exist_ok=True)
        bad = dataclasses.replace(settings, flutter_home=path)
        assert flutter_env.MISSING_COPY in flutter_env.ready(bad)


@pytest.mark.parametrize("case", CASES)
def test_an_android_sdk_breaking_the_path_rules_is_refused(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, case: str
) -> None:
    m = make_machine(tmp_path / "m", monkeypatch)
    path = _rules_cases(tmp_path, monkeypatch)[case]
    import dataclasses

    settings = dataclasses.replace(
        m.settings, data_dir=tmp_path / "data", workspaces_dir=tmp_path / "data" / "workspaces"
    )
    assert flutter_env.path_refusal(path, settings) is not None
    if path != Path("/") and path not in (config.REPO_ROOT, config.REPO_ROOT.parent):
        shutil.copytree(m.android, path, dirs_exist_ok=True)
        bad = dataclasses.replace(settings, android_home=str(path))
        assert flutter_env.MISSING_ANDROID in flutter_env.ready(bad)


def test_allowed_places_pass_the_path_rules(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    m = make_machine(tmp_path, monkeypatch)
    assert flutter_env.path_refusal(m.fh, m.settings) is None  # inside the data folder
    monkeypatch.setenv("HOME", str(tmp_path))
    assert flutter_env.path_refusal(tmp_path / "Android" / "Sdk", m.settings) is None  # inside HOME


# --- prepare (section 6.1) ---


def test_prepare_makes_the_skeleton_in_the_sandbox(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    m = make_machine(tmp_path, monkeypatch)
    folder = m.settings.workspaces_dir / "new-app"
    LiveFlutterKit().prepare(folder, m.settings)
    calls = m.tool_calls()
    assert [c["key"] for c in calls] == ["create"]
    argv = calls[0]["argv"]
    assert argv[argv.index("--suppress-analytics") + 1 :] == list(CREATE)
    assert list(CREATE) == [
        "create",
        "--platforms=android",
        "--org=dev.appfactory",
        "--project-name=factory_app",
        "--empty",
        "--no-pub",
        ".",
    ]
    assert calls[0]["cwd"] == str(folder.resolve())
    sandboxed = [c for c in m.bwrap_calls() if "--" in c["argv"]]
    assert len(sandboxed) == 1 and "--share-net" not in sandboxed[0]["argv"]
    for gone in ("README.md", ".idea", "factory_app.iml", "android/factory_app_android.iml"):
        assert not (folder / gone).exists(), gone
    for kept in (
        ".metadata",
        ".gitignore",
        "analysis_options.yaml",
        "android/gradlew",
        "android/app/build.gradle.kts",
        "pubspec.lock",
    ):
        assert (folder / kept).is_file(), kept
    assert "material_ui: ^1.1.0" in (folder / "pubspec.yaml").read_text()
    main = (folder / "lib" / "main.dart").read_text()
    assert main == flutter_target.MAIN_DART
    imports = [ln for ln in main.splitlines() if ln.startswith("import ")]
    assert imports == ["import 'package:flutter/widgets.dart';"]
    # the per-command copies went to the artifacts folder, never the workspace, and are gone
    assert not list(m.settings.artifacts_dir.glob("sandbox-*"))


def test_prepare_does_nothing_when_pubspec_exists(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    m = make_machine(tmp_path, monkeypatch)
    before = (m.ws / "lib" / "main.dart").read_text()
    LiveFlutterKit().prepare(m.ws, m.settings)
    assert m.tool_calls() == []
    assert (m.ws / "lib" / "main.dart").read_text() == before


def test_a_failed_create_stops_with_fixed_words(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    m = make_machine(tmp_path, monkeypatch, tool={"create": {"rc": 1, "stderr": "boom RAW-K8"}})
    with pytest.raises(FlutterStopError) as err:
        LiveFlutterKit().prepare(m.settings.workspaces_dir / "new-app", m.settings)
    assert "RAW-K8" not in err.value.reason
