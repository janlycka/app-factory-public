"""C1: the CLI (ADR-019 sections 2.2, 4.2). `factory flutter setup` with fakes finds the
source SDK in ADR-019 4.2's order, refuses a Flutter folder that breaks the path rules and
an existing copy without `--refresh`, turns analytics off with the factory's `HOME`, writes
`gradle.properties` with `org.gradle.daemon=false`, runs create, pub get and the warm build
(`--target-platform=android-x64`, timeout 1800 s) with network and the SDK and pub cache
writable, without the per-command copies, prints the ready list and writes `ready.json`
last with the warmed Android plugins. `factory answer <run> spec --approve --target
flutter-android --builder opencode` prints both warnings and sends the flag. The usage
text lists them."""

import json
import shutil
from pathlib import Path
from typing import Any

import pytest

from app_factory import cli, flutter_env, nodes, outside_builder
from app_factory.flutter_checks import BUILD, BUILD_ARM64, CREATE, PUB_GET
from flutter_fakes import WARM_PLUGIN, Machine, make_machine
from outside_fakes import PHONE_IDEA, oc_phone_success, stand_in

# --- flutter setup ---


def _source(m: Machine, tmp_path: Path) -> Path:
    """Turn the machine's SDK copy into the source SDK: no copy, no `ready.json`."""
    src = tmp_path / "source-flutter"
    shutil.move(str(m.sdk), src)
    tool = (src / flutter_env.DART).read_text()
    for name in ("flutter", "dart"):
        (src / "bin" / name).write_text(tool)
        (src / "bin" / name).chmod(0o755)
    (m.fh / "ready.json").unlink()
    return src


def _env(m: Machine, monkeypatch: pytest.MonkeyPatch, src: Path | None) -> None:
    monkeypatch.setenv("FACTORY_DATA_DIR", str(m.settings.data_dir))
    monkeypatch.setenv("FACTORY_ENV_FILE", str(m.tmp / ".env"))
    monkeypatch.setenv("FACTORY_ANDROID_HOME", str(m.android))
    if src is not None:
        monkeypatch.setenv("FACTORY_FLUTTER_SDK", str(src))
    else:
        monkeypatch.delenv("FACTORY_FLUTTER_SDK", raising=False)


def _setup_machine(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> tuple[Machine, Path]:
    m = make_machine(tmp_path, monkeypatch)
    plugin = m.fh / "home/.pub-cache/hosted/pub.dev" / f"{WARM_PLUGIN[0]}-{WARM_PLUGIN[1]}"
    m.set_tool({"plugins": [{"name": WARM_PLUGIN[0], "path": str(plugin), "dependencies": []}]})
    src = _source(m, tmp_path)
    _env(m, monkeypatch, src)
    return m, src


def test_setup_copies_warms_and_writes_ready_json_last(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    m, src = _setup_machine(tmp_path, monkeypatch)
    timeouts: list[tuple[list[str], float]] = []
    real_run = flutter_env.run

    def spy_run(argv: Any, **kw: Any) -> flutter_env.Result:
        timeouts.append((list(argv), kw["timeout"]))
        return real_run(argv, **kw)

    monkeypatch.setattr(flutter_env, "run", spy_run)
    ready_seen: list[bool] = []
    real_items = flutter_env.ready_items

    def spy_items(settings: Any, framework: str | None = None, **kw: Any) -> Any:
        ready_seen.append((m.fh / "ready.json").exists())
        return real_items(settings, framework, **kw)

    monkeypatch.setattr(flutter_env, "ready_items", spy_items)
    code = cli.main(["flutter", "setup"])
    out = capsys.readouterr().out
    assert code == 0, out
    # the copy: the same files as the source
    assert sorted(p.relative_to(m.sdk).as_posix() for p in m.sdk.rglob("*")) == sorted(
        p.relative_to(src).as_posix() for p in src.rglob("*")
    )
    calls = m.tool_calls()
    # M18: the initial warm build is followed by five package attempts and an arm64 build.
    assert [c["key"] for c in calls] == [
        "config",
        "dart-analytics",
        "create",
        *["pub get", "build"] * 6,
        "build",
    ]
    assert calls[0]["argv"] == ["config", "--no-analytics"]
    assert calls[1]["argv"] == ["--disable-analytics"]
    for c in calls[:2]:
        assert c["env"]["HOME"] == str(m.fh / "home")
    rest = [c["argv"][c["argv"].index("--suppress-analytics") + 1 :] for c in calls[2:]]
    assert rest == [list(CREATE), *[list(PUB_GET), list(BUILD)] * 6, list(BUILD_ARM64)]
    assert (m.fh / "home/.gradle/gradle.properties").read_text() == "org.gradle.daemon=false\n"
    sandboxed = [c for c in m.bwrap_calls() if "--" in c["argv"]]
    assert len(sandboxed) == 14
    sdk, pub = str(m.sdk.resolve()), str((m.fh / "home/.pub-cache").resolve())
    for c in sandboxed:
        argv = c["argv"]
        assert "--share-net" in argv
        assert argv[argv.index(sdk) - 1] == "--bind" and argv[argv.index(pub) - 1] == "--bind"
        assert "--file" not in argv
        assert argv.count("--tmpfs") == 1  # /tmp only: no tmpfs over bin/cache
        assert all(src_ == dst for _m, src_, dst, _e in c["binds"])  # no per-command copies
    build = [t for a, t in timeouts if a[-len(BUILD) :] == list(BUILD)]
    assert build == [1800.0] * 6
    ready = json.loads((m.fh / "ready.json").read_text())
    assert ready["frameworkVersion"] == "3.50.1"
    assert ready["android_plugins"] == [{"name": WARM_PLUGIN[0], "version": WARM_PLUGIN[1]}]
    assert ready_seen == [False]  # the ready list was printed before ready.json was written
    for words in ("sandbox", "Flutter copy", "Android SDK", "AVD", "KVM"):
        assert any(words in line for line in out.splitlines()), words
    assert not (m.fh / "setup-skeleton").exists()
    assert flutter_env.ready(m.settings) == []


def test_an_existing_copy_needs_refresh(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    m, _src = _setup_machine(tmp_path, monkeypatch)
    assert cli.main(["flutter", "setup"]) == 0
    m.tool_log.unlink()
    capsys.readouterr()
    assert cli.main(["flutter", "setup"]) == 3
    assert "--refresh" in capsys.readouterr().err
    assert m.tool_calls() == []
    (m.sdk / "stale-file").write_text("old")
    assert cli.main(["flutter", "setup", "--refresh"]) == 0
    assert not (m.sdk / "stale-file").exists()


def test_a_flutter_home_breaking_the_path_rules_is_refused(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    m, _src = _setup_machine(tmp_path, monkeypatch)
    monkeypatch.setenv("FACTORY_FLUTTER_HOME", str(m.settings.data_dir))
    assert cli.main(["flutter", "setup"]) == 3
    assert "path rules" in capsys.readouterr().err
    assert m.tool_calls() == []
    assert not (m.settings.data_dir / "sdk").exists()


def _sdk_at(root: Path) -> Path:
    (root / "bin" / "cache").mkdir(parents=True)
    (root / "bin" / "flutter").write_text("#!/bin/sh\n")
    (root / "bin" / "flutter").chmod(0o755)
    (root / "bin" / "cache" / "flutter.version.json").write_text('{"frameworkVersion": "3.50.1"}')
    return root


def test_the_source_sdk_is_found_in_order(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    m = make_machine(tmp_path, monkeypatch)
    home = tmp_path / "home"
    monkeypatch.setenv("HOME", str(home))
    import dataclasses

    plain = dataclasses.replace(m.settings, flutter_sdk=None)
    assert flutter_env.source_sdk(plain) is None
    home_flutter = _sdk_at(home / "flutter")
    assert flutter_env.source_sdk(plain) == home_flutter
    dev = _sdk_at(home / "development" / "flutter")
    assert flutter_env.source_sdk(plain) == dev
    on_path = _sdk_at(tmp_path / "opt" / "flutter")
    monkeypatch.setenv("PATH", f"{on_path / 'bin'}:/usr/bin:/bin")
    assert flutter_env.source_sdk(plain) == on_path
    named = _sdk_at(tmp_path / "named")
    assert flutter_env.source_sdk(dataclasses.replace(plain, flutter_sdk=str(named))) == named
    # a named folder without the SDK's files is refused, not passed over
    assert flutter_env.source_sdk(dataclasses.replace(plain, flutter_sdk=str(tmp_path))) is None


# --- answer --target ---


def test_answer_with_the_target_prints_both_warnings_and_sends_it(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    fake = stand_in(tmp_path / "oc", [oc_phone_success()])
    monkeypatch.setenv("FACTORY_DATA_DIR", str(tmp_path / "data"))
    monkeypatch.setenv("FACTORY_ENV_FILE", str(tmp_path / ".env"))
    monkeypatch.setenv("FACTORY_OPENCODE_BIN", str(fake.program))
    monkeypatch.setenv("FACTORY_SCENARIO", "flutter")
    monkeypatch.delenv("FACTORY_BUILDER", raising=False)
    assert cli.main(["run", PHONE_IDEA]) == 0
    run_id = capsys.readouterr().out.split("run ", 1)[1].split(":", 1)[0]
    argv = [
        "answer",
        run_id,
        "spec",
        "--approve",
        "--criteria",
        "c01,c02,c03",
        "--target",
        "flutter-android",
        "--builder",
        "opencode",
    ]
    code = cli.main(argv)
    out = capsys.readouterr().out
    assert code == 0, out
    lines = out.splitlines()
    target_line = next(n for n, ln in enumerate(lines) if ln.endswith(nodes.FLUTTER_WARNING))
    builder_line = next(n for n, ln in enumerate(lines) if ln.endswith(outside_builder.WARNING))
    first_run = next(n for n, ln in enumerate(lines) if f"run {run_id}" in ln)
    assert target_line < first_run and builder_line < first_run
    assert "waiting for result approval" in out
    from app_factory.config import Settings
    from app_factory.runner import Engine

    engine = Engine(Settings.for_data_dir(tmp_path / "data", env_file=tmp_path / ".env"))
    try:
        values = engine.state(run_id).values
        assert values["spec_approval"]["target"] == "flutter-android"
        assert values["plan"]["target"] == "flutter-android"
    finally:
        engine.close()


def test_target_is_for_answer_spec_only(capsys: pytest.CaptureFixture[str]) -> None:
    assert cli.main(["answer", "r-x", "result", "--accept", "--target", "flutter-android"]) == 2
    assert "--target" in capsys.readouterr().err


def test_the_usage_text_lists_them(capsys: pytest.CaptureFixture[str]) -> None:
    assert "factory flutter setup [--refresh]" in (cli.__doc__ or "")
    assert "--target" in (cli.__doc__ or "")
    assert cli.main(["--help"]) == 0
    assert "flutter" in capsys.readouterr().out
    assert cli.main(["answer", "--help"]) == 0
    assert "--target" in capsys.readouterr().out
    assert cli.main(["flutter", "--help"]) == 0
    assert "setup" in capsys.readouterr().out
    assert cli.main(["flutter", "setup", "--help"]) == 0
    assert "--refresh" in capsys.readouterr().out
