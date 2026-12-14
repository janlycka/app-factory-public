"""P1, P2: setup warms the fixed package list and builds it for arm64."""

import json
from collections.abc import Sequence
from pathlib import Path

import pytest
import yaml

from app_factory import flutter_checks, flutter_env
from app_factory.config import Settings
from test_m16_c1_cli import _setup_machine

BASE = ("shared_preferences", "path_provider")
EXTRA = ("url_launcher", "share_plus", "mobile_scanner", "image_picker", "sqflite")
WARM = BASE + EXTRA
ARM64 = (*flutter_checks.BUILD[:-1], "--target-platform=android-arm64")
VERSIONS = {name: f"{i}.2.3" for i, name in enumerate(WARM, 1)}


def _fake_setup(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    *,
    fail: dict[tuple[str, tuple[str, ...]], flutter_env.Result] | None = None,
) -> tuple[Settings, list[tuple[str, tuple[str, ...], float]]]:
    machine, source = _setup_machine(tmp_path, monkeypatch)
    monkeypatch.setattr(flutter_env, "source_sdk", lambda _settings: source)
    real_execute = flutter_env.execute_setup  # only create goes through the stand-in SDK
    calls: list[tuple[str, tuple[str, ...], float]] = []

    def execute(
        command: Sequence[str], ws: Path, settings: Settings, *, timeout: float
    ) -> flutter_env.Result:
        if tuple(command) == flutter_checks.CREATE:
            calls.append(("create", (), timeout))
            return real_execute(command, ws, settings, timeout=timeout)
        kind = {
            flutter_checks.PUB_GET: "pub get",
            flutter_checks.BUILD: "build",
            ARM64: "arm64",
        }[tuple(command)]
        spec = yaml.safe_load((ws / "pubspec.yaml").read_text(encoding="utf-8"))
        names = tuple(name for name in spec["dependencies"] if name in WARM)
        calls.append((kind, names, timeout))
        lock = ws / "pubspec.lock"
        plugins = ws / flutter_env.PLUGINS_FILE
        config = ws / ".dart_tool/package_config.json"
        graph = ws / ".dart_tool/package_graph.json"
        registrant = (
            ws / "android/app/src/main/java/io/flutter/plugins/GeneratedPluginRegistrant.java"
        )
        packages = {name: {"version": VERSIONS[name]} for name in names}
        packages["material_ui"] = {"version": "1.12.0"}
        android = [
            {"name": f"{name}_android", "path": f"/{name}_android-{VERSIONS[name]}"}
            for name in names
        ]
        if kind == "pub get":
            lock.write_text(json.dumps({"packages": packages}), encoding="utf-8")
            plugins.write_text(json.dumps({"plugins": {"android": android}}), encoding="utf-8")
            config.parent.mkdir(exist_ok=True)
            config.write_text(json.dumps(names), encoding="utf-8")
            graph.write_text(json.dumps(names), encoding="utf-8")
            registrant.parent.mkdir(parents=True, exist_ok=True)
            registrant.write_text("\n".join(names), encoding="utf-8")
        else:
            assert json.loads(lock.read_text(encoding="utf-8"))["packages"] == packages
            assert json.loads(plugins.read_text(encoding="utf-8"))["plugins"]["android"] == android
            assert json.loads(config.read_text(encoding="utf-8")) == list(names)
            assert json.loads(graph.read_text(encoding="utf-8")) == list(names)
            assert registrant.read_text(encoding="utf-8").splitlines() == list(names)
        return (fail or {}).get((kind, names), flutter_env.Result(0, "", "", 0))

    monkeypatch.setattr(flutter_env, "execute_setup", execute)
    return machine.settings, calls


def test_setup_drops_each_broken_package_and_tries_the_next(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """P1: failed pub get and failed build each drop a package and report the reason."""
    url = (*BASE, "url_launcher")
    share = (*url, "share_plus")
    scan = (*url, "mobile_scanner")
    image = (*scan, "image_picker")
    sqlite = (*scan, "sqflite")
    settings, calls = _fake_setup(
        tmp_path,
        monkeypatch,
        fail={
            ("pub get", share): flutter_env.Result(1, "", "broken solve", 0),
            ("build", image): flutter_env.Result(None, "", "", 0, timed_out=True),
            ("build", sqlite): flutter_env.Result(1, "", "broken build", 0),
        },
    )
    messages: list[str] = []
    flutter_env.setup(settings, refresh=False, say=messages.append)
    assert [(kind, names) for kind, names, _ in calls] == [
        ("create", ()),
        ("pub get", BASE),
        ("build", BASE),
        ("pub get", url),
        ("build", url),
        ("pub get", share),
        ("pub get", scan),
        ("build", scan),
        ("pub get", image),
        ("build", image),
        ("pub get", sqlite),
        ("build", sqlite),
        ("arm64", scan),
    ]
    for package, reason in (
        ("share_plus", "pub get failed"),
        ("image_picker", "warm build timed out"),
        ("sqflite", "warm build failed"),
    ):
        assert any(line.startswith(f"dropped {package}: ") and reason in line for line in messages)
    ready = flutter_env.read_ready(settings)
    assert ready["warm"] == list(scan)
    assert ready["arm64"] is True
    assert ready["packages"] == {**{name: VERSIONS[name] for name in scan}, "material_ui": "1.12.0"}
    assert ready["android_plugins"] == [
        {"name": f"{name}_android", "version": VERSIONS[name]} for name in scan
    ]


@pytest.mark.parametrize(
    ("result", "reason"),
    [
        (flutter_env.Result(0, "", "", 0), None),
        (flutter_env.Result(1, "", "broken build", 0), "exit code 1"),
        (flutter_env.Result(None, "", "", 0, timed_out=True), "timed out"),
    ],
)
def test_setup_records_arm64_and_the_resolved_versions(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, result: flutter_env.Result, reason: str | None
) -> None:
    """P2: the final build uses arm64 and its result is recorded even if it fails."""
    settings, calls = _fake_setup(tmp_path, monkeypatch, fail={("arm64", WARM): result})
    messages: list[str] = []
    flutter_env.setup(settings, refresh=False, say=messages.append)
    failures = [line for line in messages if line.startswith("arm64 warm build failed:")]
    assert failures == ([f"arm64 warm build failed: {reason}"] if reason else [])
    # close-out item 3: the printed ready line follows this build, not the ready.json
    # setup removed before it (a passing build printed "missing" on 8 December)
    item = [line for line in messages if flutter_env.ARM64_ITEM in line]
    if result.rc == 0:
        assert item == [f"ok       {flutter_env.ARM64_ITEM}"]
    else:
        assert item == [f"missing  {flutter_env.ARM64_ITEM}: {flutter_env.MISSING_ARM64}"]
    ready = flutter_env.read_ready(settings)
    assert calls[-1] == ("arm64", WARM, 1800.0)
    assert [time for kind, _, time in calls if kind == "build"] == [1800.0] * 6
    assert ready["warm"] == list(WARM)
    assert ready["arm64"] is (result.rc == 0)
    assert {name: ready["packages"][name] for name in WARM} == VERSIONS


@pytest.mark.parametrize("kind", ["pub get", "build"])
def test_the_first_two_packages_are_required(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, kind: str
) -> None:
    """P1: a failure warming the base pair still stops setup."""
    settings, calls = _fake_setup(
        tmp_path, monkeypatch, fail={(kind, BASE): flutter_env.Result(1, "", "", 0)}
    )
    with pytest.raises(flutter_env.SetupError):
        flutter_env.setup(settings, refresh=False, say=lambda _line: None)
    assert calls[-1][:2] == (kind, BASE)
    assert not flutter_env.ready_path(settings).exists()
