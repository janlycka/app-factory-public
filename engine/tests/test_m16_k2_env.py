"""K2: the environment inside the sandbox (ADR-019 section 5) is exactly `HOME`,
`PUB_CACHE`, `GRADLE_USER_HOME`, `FLUTTER_ROOT`, `ANDROID_HOME`, `PATH`, `LANG`,
`PUB_HOSTED_URL`, `FLUTTER_SUPPRESS_ANALYTICS`, and `JAVA_HOME` only when
`FACTORY_JAVA_HOME` is set; keys and `FACTORY_*` in the engine's environment never get
in (the fake logs names, never values)."""

import dataclasses
from pathlib import Path

import pytest

from app_factory.flutter_checks import LiveFlutterKit
from flutter_fakes import make_machine

NAMES = {
    "HOME",
    "PUB_CACHE",
    "GRADLE_USER_HOME",
    "FLUTTER_ROOT",
    "ANDROID_HOME",
    "PATH",
    "LANG",
    "PUB_HOSTED_URL",
    "FLUTTER_SUPPRESS_ANALYTICS",
}
SECRETS = (
    "OPENROUTER_API_KEY",
    "ANTHROPIC_API_KEY",
    "FACTORY_API_TOKEN",
    "GITHUB_TOKEN",
    "FACTORY_X",
)


def _secrets(monkeypatch: pytest.MonkeyPatch) -> None:
    for name in SECRETS:
        monkeypatch.setenv(name, f"secret-value-{name}")


def test_exactly_the_fixed_names_and_no_key(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    # the offline pub get fails once, so the network one runs too (close-out S7)
    m = make_machine(tmp_path, monkeypatch, tool={"pub get --offline": {"first": {"rc": 69}}})
    _secrets(monkeypatch)
    LiveFlutterKit(m.settings).check(m.request())
    calls = m.tool_calls()
    assert {c["key"] for c in calls} >= {"pub get", "pub get --offline", "analyze", "test:criteria"}
    for c in calls:
        assert set(c["env_names"]) - {"PWD"} == NAMES, c["key"]
        assert not set(SECRETS) & set(c["env_names"])
        env = c["env"]
        assert env["HOME"] == str(m.fh / "home")
        assert env["PUB_CACHE"] == str(m.fh / "home" / ".pub-cache")
        assert env["GRADLE_USER_HOME"] == str(m.fh / "home" / ".gradle")
        assert env["FLUTTER_ROOT"] == str(m.sdk)
        assert env["ANDROID_HOME"] == str(m.android)
        assert env["PATH"] == f"{m.sdk}/bin:{m.sdk}/bin/cache/dart-sdk/bin:/usr/bin:/bin"
        assert env["LANG"] == "C.UTF-8"
        assert env["PUB_HOSTED_URL"] == "https://pub.dev"
        assert env["FLUTTER_SUPPRESS_ANALYTICS"] == "true"
    text = m.tool_log.read_text() + (m.logs / "bwrap.jsonl").read_text()
    assert "secret-value" not in text


def test_java_home_only_when_set(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    m = make_machine(tmp_path, monkeypatch, java_home="/usr/lib/jvm/java-17")
    _secrets(monkeypatch)
    LiveFlutterKit(m.settings).check(m.request())
    for c in m.tool_calls():
        assert set(c["env_names"]) - {"PWD"} == NAMES | {"JAVA_HOME"}
        assert c["env"]["JAVA_HOME"] == "/usr/lib/jvm/java-17"
    plain = dataclasses.replace(m.settings, java_home=None)
    m.tool_log.unlink()
    LiveFlutterKit(plain).check(m.request())
    assert all("JAVA_HOME" not in c["env_names"] for c in m.tool_calls())
