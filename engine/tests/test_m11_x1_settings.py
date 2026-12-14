"""X1: finding the outside builder's program and the spec approval's builder list
(ADR-017 sections 2.1, 2.2, 2.4).

The setting, then the engine's `PATH`, then the known place under HOME; a setting naming a
missing file is "not found" and does not fall through; a path inside `workspaces_dir`
(also through a symlink), a folder or a file that is not executable is "not found".
`FACTORY_BUILDER` preselects and falls back to `native` when unavailable. An outside
builder is unavailable when the spec's target is not `web-small`."""

import dataclasses
from pathlib import Path

import pytest

from app_factory import nodes, outside_builder
from app_factory.config import Settings
from app_factory.runner import Engine
from outside_fakes import settings_for, stand_in


@pytest.fixture
def nowhere(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    """An empty PATH and HOME: nothing is found unless a test puts it there."""
    home = tmp_path / "home"
    (home / "empty").mkdir(parents=True)
    monkeypatch.setenv("PATH", str(home / "empty"))
    monkeypatch.setenv("HOME", str(home))
    return home


def _program(folder: Path, name: str) -> Path:
    return stand_in(folder, [[]], name=name).program


def test_the_setting_is_used_when_it_names_a_program(tmp_path: Path, nowhere: Path) -> None:
    prog = _program(tmp_path / "bin", "opencode")
    settings = settings_for(tmp_path, opencode_bin=str(prog))
    assert outside_builder.find("opencode", settings) == prog.resolve()
    assert outside_builder.find("claude-code", settings) is None
    assert outside_builder.find("native", settings) is None


def test_a_setting_naming_a_missing_file_does_not_fall_through(
    tmp_path: Path, nowhere: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    on_path = _program(tmp_path / "path", "opencode")
    monkeypatch.setenv("PATH", str(on_path.parent))
    known = _program(nowhere / ".opencode" / "bin", "opencode")
    settings = settings_for(tmp_path, opencode_bin=str(tmp_path / "gone" / "opencode"))
    assert outside_builder.find("opencode", settings) is None
    # without the setting: PATH first, then the known place
    plain = settings_for(tmp_path)
    assert outside_builder.find("opencode", plain) == on_path.resolve()
    monkeypatch.setenv("PATH", str(nowhere / "empty"))
    assert outside_builder.find("opencode", plain) == known.resolve()


def test_the_known_places(tmp_path: Path, nowhere: Path) -> None:
    plain = settings_for(tmp_path)
    assert outside_builder.find("opencode", plain) is None
    assert outside_builder.find("claude-code", plain) is None
    oc = _program(nowhere / ".opencode" / "bin", "opencode")
    cc = _program(nowhere / ".local" / "bin", "claude")
    assert outside_builder.find("opencode", plain) == oc.resolve()
    assert outside_builder.find("claude-code", plain) == cc.resolve()


def test_claude_is_found_on_path(tmp_path: Path, nowhere: Path, monkeypatch: pytest.MonkeyPatch):
    cc = _program(tmp_path / "path", "claude")
    monkeypatch.setenv("PATH", str(cc.parent))
    assert outside_builder.find("claude-code", settings_for(tmp_path)) == cc.resolve()


def test_unusable_programs_are_not_found(tmp_path: Path, nowhere: Path) -> None:
    settings = settings_for(tmp_path)
    inside = _program(settings.workspaces_dir / "r-1", "opencode")
    link = tmp_path / "bin" / "opencode-link"
    link.parent.mkdir(parents=True)
    link.symlink_to(inside)
    folder = tmp_path / "folder"
    folder.mkdir()
    plain = tmp_path / "plain"
    plain.write_text("#!/bin/sh\n")
    plain.chmod(0o644)
    for bad in (inside, link, folder, plain, Path("relative/opencode")):
        s = dataclasses.replace(settings, opencode_bin=str(bad))
        assert outside_builder.find("opencode", s) is None, bad
    assert outside_builder.usable(inside, settings) is None


def test_factory_builder_is_read_and_checked(tmp_path: Path) -> None:
    env = {
        "FACTORY_DATA_DIR": str(tmp_path / "data"),
        "FACTORY_ENV_FILE": str(tmp_path / ".env"),
        "FACTORY_BUILDER": "opencode",
        "FACTORY_OPENCODE_BIN": "/opt/oc/opencode",
        "FACTORY_CLAUDE_CODE_BIN": "/opt/cc/claude",
        "FACTORY_OPENCODE_PROVIDER": "my-server",
    }
    s = Settings.from_env(env)
    assert (s.builder, s.opencode_bin, s.claude_code_bin, s.opencode_provider) == (
        "opencode",
        "/opt/oc/opencode",
        "/opt/cc/claude",
        "my-server",
    )
    d = Settings.from_env({k: v for k, v in env.items() if not k.startswith("FACTORY_B")})
    assert d.builder == "native" and d.opencode_provider == "my-server"
    with pytest.raises(ValueError, match="FACTORY_BUILDER"):
        Settings.from_env({**env, "FACTORY_BUILDER": "codex"})
    with pytest.raises(ValueError, match="FACTORY_OPENCODE_PROVIDER"):
        Settings.from_env({**env, "FACTORY_OPENCODE_PROVIDER": "a b"})


WEB = {"run_id": "r-1", "spec": {"title": "t", "text": "A one-page web app."}}


def test_the_builder_list_and_its_default(tmp_path: Path, nowhere: Path) -> None:
    prog = _program(tmp_path / "bin", "opencode")
    settings = settings_for(tmp_path, opencode_bin=str(prog), builder="opencode")
    choice = nodes.builder_choice(WEB, settings)  # type: ignore[arg-type]
    assert choice["builders"] == [
        {"name": "native", "label": "Built-in builder", "available": True, "warning": None},
        {"name": "opencode", "label": "OpenCode", "available": True,
         "warning": outside_builder.WARNING},
        {"name": "claude-code", "label": "Claude Code", "available": False,
         "warning": outside_builder.WARNING},
    ]  # fmt: skip
    assert choice["builder_default"] == "opencode"
    assert outside_builder.WARNING == (
        "This builder uses its own tools; App Factory checks its result, not its steps."
    )
    # preselected but unavailable: native
    unavailable = dataclasses.replace(settings, builder="claude-code")
    assert nodes.builder_choice(WEB, unavailable)["builder_default"] == "native"  # type: ignore[arg-type]


def test_only_outside_builders_are_available_for_flutter(tmp_path: Path, nowhere: Path) -> None:
    """M16 (ADR-019 section 2.1, T1) turned this round: before it an outside builder was
    unavailable for Flutter; now only outside builders build a phone app."""
    prog = _program(tmp_path / "bin", "opencode")
    settings = settings_for(tmp_path, prog, builder="opencode")
    flutter = {"run_id": "r-1", "spec": {"title": "t", "text": "A Flutter app for Android."}}
    choice = nodes.builder_choice(flutter, settings)  # type: ignore[arg-type]
    assert [b["available"] for b in choice["builders"]] == [False, True, True]
    assert choice["builders"][0]["why"] == "The built-in builder builds web pages only."
    assert choice["builder_default"] == "opencode"
    assert nodes.target_of("A Flutter app") == "flutter-android"
    assert nodes.target_of("A web page") == "web-small"


def test_the_spec_approval_payload_carries_the_builders(tmp_path: Path, nowhere: Path) -> None:
    prog = _program(tmp_path / "bin", "opencode")
    engine = Engine(settings_for(tmp_path, prog))  # the happy scenario: native builds
    try:
        run_id = engine.start("a shopping list")
        pending = engine.view(run_id).pending
        assert pending is not None and pending["kind"] == "spec"
        assert [(b["name"], b["available"]) for b in pending["builders"]] == [
            ("native", True),
            ("opencode", True),
            ("claude-code", True),
        ]
        assert pending["builder_default"] == "native"
        # no builder in the answer: native, as before
        engine.answer(run_id, "spec", {"decision": "approve"}, "t")
        values = engine.state(run_id).values
        assert values["plan"]["builder"] == "native"
        assert values["spec_approval"]["builder"] == "native"
        assert values["spec_approval"]["builder_warning"] is None
        assert "outside" not in values["builds"][-1]
    finally:
        engine.close()
