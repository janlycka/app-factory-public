"""Close-out S7: `pub-get` tries `pub get --offline` first and runs the network `pub get`
only when that fails, so the plugin versions setup warmed stay chosen (a network `pub get`
picks the newest and the build then fails `needs a download`). The pubspec check still
comes before any `pub get`; a timeout or a refusal of the offline one does not fall back
to the network."""

from pathlib import Path

import pytest

from app_factory import flutter_checks
from app_factory.flutter_checks import LiveFlutterKit
from flutter_fakes import WARM_PLUGIN, Machine, item, make_machine


def _plugins(m: Machine, version: str) -> list[dict[str, object]]:
    pub = m.fh / "home/.pub-cache/hosted/pub.dev"
    path = pub / f"{WARM_PLUGIN[0]}-{version}"
    (path / "android").mkdir(parents=True, exist_ok=True)
    return [{"name": WARM_PLUGIN[0], "path": str(path), "dependencies": []}]


def test_offline_first_keeps_the_warmed_version_and_needs_no_network(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    m = make_machine(tmp_path, monkeypatch, tool={"test:criteria": {"pass": "all"}})
    warmed, newer = _plugins(m, WARM_PLUGIN[1]), _plugins(m, "2.9.0")
    m.set_tool(
        {
            "test:criteria": {"pass": "all"},
            "pub get --offline": {"plugins": warmed},
            "pub get": {"plugins": newer},  # the network picks the newest
        }
    )
    result = LiveFlutterKit(m.settings).check(m.request(only=None))
    assert "pub get" not in m.commands()
    assert m.commands()[0] == "pub get --offline"
    assert item(result, "pub-get")["passed"] is True
    assert item(result, "flutter-build-debug")["passed"] is True, result["items"]


def test_the_network_pub_get_runs_only_when_offline_fails(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    m = make_machine(
        tmp_path,
        monkeypatch,
        tool={"pub get --offline": {"first": {"rc": 69}}, "test:criteria": {"pass": "all"}},
    )
    result = LiveFlutterKit(m.settings).check(m.request())
    assert m.commands()[:2] == ["pub get --offline", "pub get"]
    assert m.commands().count("pub get") == 1
    assert item(result, "pub-get")["passed"] is True
    net = [c for c in m.bwrap_calls() if "--share-net" in c["argv"]]
    assert len(net) == 1


def test_both_failing_fails_pub_get_and_skips_the_rest(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    m = make_machine(
        tmp_path, monkeypatch, tool={"pub get --offline": {"rc": 69}, "pub get": {"rc": 65}}
    )
    result = LiveFlutterKit(m.settings).check(m.request(only=None))
    assert m.commands() == ["pub get --offline", "pub get"]
    assert item(result, "pub-get")["detail"] == "failed"
    assert all(i["detail"] == "skipped" for i in result["items"][1:])


def test_an_offline_timeout_does_not_go_to_the_network(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    m = make_machine(tmp_path, monkeypatch, tool={"pub get --offline": {"sleep": 60}})
    monkeypatch.setitem(flutter_checks.TIMEOUTS, "pub_get_offline", 1.0)
    result = LiveFlutterKit(m.settings).check(m.request())
    assert m.commands() == ["pub get --offline"]
    assert item(result, "pub-get")["detail"] == "timeout"
