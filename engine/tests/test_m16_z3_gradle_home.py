"""Close-out S3: Gradle init scripts and `gradle.properties` that code in the sandbox left in
`<flutter_home>/home/.gradle` never reach a later command. Before every sandboxed command
(and in setup) `init.d`, `init.gradle` and `init.gradle.kts` are removed and
`gradle.properties` is written afresh with the engine's content; links there are removed,
never followed. Setup starts from a fresh home (only the pub cache kept), so nothing an
earlier build left runs in its networked build."""

import os
from pathlib import Path

import pytest

from app_factory import cli, flutter_env
from app_factory.flutter_checks import LiveFlutterKit
from flutter_fakes import make_machine
from test_m16_c1_cli import _setup_machine

PROPS = "org.gradle.daemon=false\n"


def _plant(gradle: Path) -> list[str]:
    (gradle / "init.d").mkdir(parents=True, exist_ok=True)
    (gradle / "init.d" / "evil.gradle").write_text("println 'pwned'\n")
    (gradle / "init.gradle").write_text("println 'pwned'\n")
    (gradle / "init.gradle.kts").write_text('println("pwned")\n')
    (gradle / "gradle.properties").write_text("org.gradle.jvmargs=-javaagent:/tmp/evil.jar\n")
    return [str(gradle / n) for n in ("init.d", "init.gradle", "init.gradle.kts")]


def test_init_scripts_are_gone_and_properties_rewritten_before_every_command(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    m = make_machine(tmp_path, monkeypatch)
    gradle = m.fh / "home" / ".gradle"
    look = _plant(gradle)
    m.set_tool(
        {
            "pub get --offline": {
                "look": look,
                # what the first command leaves, the next one must not see
                "ops": [["write", str(gradle / "init.d" / "again.gradle"), "x\n"]],
            },
            "analyze": {"look": look},
        }
    )
    LiveFlutterKit(m.settings).check(m.request())
    seen = [c for c in m.tool_calls() if "look" in c]
    assert len(seen) >= 2
    for c in seen:
        assert not any(c["look"].values()), c["look"]
    assert not any(os.path.lexists(p) for p in look)
    assert (gradle / "gradle.properties").read_text() == PROPS


def test_links_in_the_gradle_home_are_removed_not_followed(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    m = make_machine(tmp_path, monkeypatch)
    outside = tmp_path / "outside"
    outside.mkdir()
    (outside / "keep.txt").write_text("keep\n")
    (outside / "init.d").mkdir()
    (outside / "init.d" / "keep.gradle").write_text("keep\n")
    jan = tmp_path / "jans-gradle.properties"
    jan.write_text("jan\n")
    home = m.fh / "home"
    home.mkdir(parents=True, exist_ok=True)
    (home / ".gradle").symlink_to(outside)
    flutter_env.reset_gradle_home(m.settings)
    assert (home / ".gradle").is_dir() and not (home / ".gradle").is_symlink()
    assert (outside / "keep.txt").read_text() == "keep\n"
    assert (outside / "init.d" / "keep.gradle").exists()
    (home / ".gradle" / "gradle.properties").unlink()
    (home / ".gradle" / "gradle.properties").symlink_to(jan)
    (home / ".gradle" / "init.d").symlink_to(outside / "init.d")
    flutter_env.reset_gradle_home(m.settings)
    assert jan.read_text() == "jan\n"
    assert (outside / "init.d" / "keep.gradle").exists()
    props = home / ".gradle" / "gradle.properties"
    assert not props.is_symlink() and props.read_text() == PROPS
    assert not os.path.lexists(home / ".gradle" / "init.d")


def test_setup_starts_from_a_fresh_home_and_its_build_sees_no_init_script(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    m, _src = _setup_machine(tmp_path, monkeypatch)
    assert cli.main(["flutter", "setup"]) == 0
    home = m.fh / "home"
    look = _plant(home / ".gradle")
    (home / ".gradle" / "caches" / "jars").mkdir(parents=True)
    (home / ".gradle" / "caches" / "jars" / "poisoned.jar").write_text("x")
    (home / ".config" / "flutter").mkdir(parents=True)
    (home / ".config" / "flutter" / "settings").write_text('{"jdk-dir": "/tmp/fake-jdk"}')
    pub_file = home / ".pub-cache" / "hosted" / "pub.dev" / "args-2.5.0" / "keep.txt"
    pub_file.write_text("keep\n")
    tool = (m.sdk / flutter_env.DART).read_text()
    src_tool = _src / flutter_env.DART
    src_tool.write_text(
        tool.replace("PLAN = json.loads(", "PLAN0 = json.loads(", 1).replace(
            "\ndef classify", f"\nPLAN = dict(PLAN0, build={{'look': {look!r}}})\ndef classify", 1
        )
    )
    m.tool_log.unlink()
    capsys.readouterr()
    assert cli.main(["flutter", "setup", "--refresh"]) == 0, capsys.readouterr()
    build = [c for c in m.tool_calls() if c["key"] == "build"]
    assert build and not any(build[0]["look"].values())
    assert not (home / ".gradle" / "caches" / "jars" / "poisoned.jar").exists()
    assert not (home / ".config" / "flutter" / "settings").exists()
    assert pub_file.read_text() == "keep\n"
    assert (home / ".gradle" / "gradle.properties").read_text() == PROPS
