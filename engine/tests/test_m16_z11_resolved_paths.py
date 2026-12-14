"""Close-out N6: the sandbox's paths are resolved once and used everywhere. With
`flutter_home` and the Android SDK reached through links, the environment (`HOME`,
`PUB_CACHE`, `GRADLE_USER_HOME`, `FLUTTER_ROOT`, `ANDROID_HOME`, `PATH`) and the started
`dart`, `--packages` and snapshot paths name the same resolved folders the binds do."""

import dataclasses
import os
from pathlib import Path

import pytest

from app_factory import flutter_env
from flutter_fakes import make_machine


@pytest.mark.parametrize("kind", ["tool", "dart"])
def test_env_and_argv_use_the_resolved_paths_of_the_binds(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, kind: str
) -> None:
    m = make_machine(tmp_path, monkeypatch)
    fh_link = tmp_path / "fh-link"
    fh_link.symlink_to(m.fh)
    android_link = tmp_path / "android-link"
    android_link.symlink_to(m.android)
    settings = dataclasses.replace(
        m.settings, flutter_home=str(fh_link), android_home=str(android_link)
    )
    scratch = m.artifacts / "scratch-z11"
    scratch.mkdir(parents=True)
    fds: list[int] = []
    try:
        argv = flutter_env.sandbox_argv(
            ["analyze"], m.ws, settings, kind=kind, scratch=scratch, fds=fds
        )
    finally:
        for fd in fds:
            os.close(fd)
    sdk, home = str(m.sdk.resolve()), str((m.fh / "home").resolve())
    android = str(m.android.resolve())
    binds = {argv[n + 2] for n, a in enumerate(argv) if a in ("--bind", "--ro-bind")}
    assert {sdk, home, android, f"{home}/.pub-cache"} <= binds
    env = {argv[n + 1]: argv[n + 2] for n, a in enumerate(argv) if a == "--setenv"}
    assert env["HOME"] == home
    assert env["PUB_CACHE"] == f"{home}/.pub-cache"
    assert env["GRADLE_USER_HOME"] == f"{home}/.gradle"
    assert env["FLUTTER_ROOT"] == sdk
    assert env["ANDROID_HOME"] == android
    assert env["PATH"] == f"{sdk}/bin:{sdk}/bin/cache/dart-sdk/bin:/usr/bin:/bin"
    cmd = argv[argv.index("--") + 1 :]
    assert cmd[0] == f"{sdk}/bin/cache/dart-sdk/bin/dart"
    if kind == "tool":
        assert cmd[1] == f"--packages={sdk}/packages/flutter_tools/.dart_tool/package_config.json"
        assert cmd[2] == f"{sdk}/bin/cache/flutter_tools.snapshot"
    assert not any(str(fh_link) in a or str(android_link) in a for a in argv)
