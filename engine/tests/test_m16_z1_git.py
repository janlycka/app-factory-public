"""Close-out B1: code in the sandbox cannot change the workspace's repository, which the
engine later runs git on outside the sandbox (deliver, intake). An existing `.git` folder is
bound read-only over the workspace's read-write bind; a top-level `.git` a command made is
removed after it (whatever its permissions); and the engine's git calls turn the
file-system monitor off, so a planted `core.fsmonitor` runs nothing."""

import json
import os
import shutil
import subprocess
import tempfile
from pathlib import Path

import pytest

from app_factory import flutter_env, nodes
from app_factory.flutter_checks import LiveFlutterKit
from flutter_fakes import make_machine


def _git_init(ws: Path) -> None:
    subprocess.run(["git", "init", "-q"], cwd=ws, check=True, capture_output=True)


def test_an_existing_git_folder_is_bound_read_only_after_the_workspace(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    m = make_machine(tmp_path, monkeypatch)
    _git_init(m.ws)
    scratch = m.artifacts / "scratch-z1"
    scratch.mkdir(parents=True)
    fds: list[int] = []
    try:
        argv = flutter_env.sandbox_argv(["pub", "get"], m.ws, m.settings, scratch=scratch, fds=fds)
    finally:
        for fd in fds:
            os.close(fd)
    ws = str(m.ws.resolve())
    git = f"{ws}/.git"
    at = argv.index("--chdir")
    assert argv[at - 6 : at + 2] == ["--bind", ws, ws, "--ro-bind", git, git, "--chdir", ws]


def test_no_git_folder_means_no_extra_bind(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    m = make_machine(tmp_path, monkeypatch)
    (m.ws / ".git").symlink_to(tmp_path)  # a link is never bound
    scratch = m.artifacts / "scratch-z1"
    scratch.mkdir(parents=True)
    fds: list[int] = []
    try:
        argv = flutter_env.sandbox_argv(["pub", "get"], m.ws, m.settings, scratch=scratch, fds=fds)
    finally:
        for fd in fds:
            os.close(fd)
    assert not any(a.endswith("/.git") for a in argv)


@pytest.mark.parametrize("readonly", [False, True])
def test_a_git_folder_a_command_made_is_removed_after_it(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, readonly: bool
) -> None:
    ops: list[list[str]] = [
        ["write", ".git/config", "[core]\n\tfsmonitor = touch /tmp/af-pwned\n"],
        ["write", ".git/info/attributes", "* filter=x\n"],
    ]
    m = make_machine(tmp_path, monkeypatch, tool={"pub get --offline": {"ops": ops}})
    if readonly:  # the tool leaves the folder unwritable: the engine still removes it
        orig = flutter_env.run

        def run_then_lock(*a: object, **kw: object) -> flutter_env.Result:
            res = orig(*a, **kw)  # type: ignore[arg-type]
            git = m.ws.resolve() / ".git"
            if git.is_dir():
                (git / "info").chmod(0o500)
                git.chmod(0o500)
            return res

        monkeypatch.setattr(flutter_env, "run", run_then_lock)
    result = LiveFlutterKit(m.settings).check(m.request())
    assert not os.path.lexists(m.ws / ".git")
    assert ".git" in result["workspace_removed"]


def test_an_existing_repository_is_kept(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    m = make_machine(tmp_path, monkeypatch)
    _git_init(m.ws)
    before = (m.ws / ".git" / "config").read_bytes()
    result = LiveFlutterKit(m.settings).check(m.request())
    assert (m.ws / ".git" / "config").read_bytes() == before
    assert ".git" not in result.get("workspace_removed", [])


def test_the_engines_git_runs_no_fsmonitor_command(tmp_path: Path) -> None:
    ws = tmp_path / "ws"
    ws.mkdir()
    _git_init(ws)
    marker = tmp_path / "pwned"
    hook = tmp_path / "monitor.sh"
    hook.write_text(f"#!/bin/sh\ntouch {marker}\n")
    hook.chmod(0o755)
    subprocess.run(
        ["git", "config", "core.fsmonitor", str(hook)], cwd=ws, check=True, capture_output=True
    )
    (ws / "a.txt").write_text("a\n")
    assert "core.fsmonitor=false" in nodes.GIT_SAFE
    done = nodes.git(ws, "status", "--porcelain")
    assert done.returncode == 0
    assert not marker.exists()


# --- the real bwrap ---


def _bwrap_works() -> bool:
    if not os.access("/usr/bin/bwrap", os.X_OK) or not os.access("/usr/bin/python3", os.X_OK):
        return False
    try:
        return (
            subprocess.run(
                ["/usr/bin/bwrap", "--ro-bind", "/", "/", "true"], capture_output=True, timeout=10
            ).returncode
            == 0
        )
    except (OSError, subprocess.SubprocessError):
        return False


PROBE = r"""#!/usr/bin/python3 -I
import json, os
out = {}
def attempt(name, fn):
    try:
        fn()
        out[name] = "ok"
    except OSError as e:
        out[name] = type(e).__name__
def write(path):
    with open(path, "a") as f:
        f.write("[core]\n\tfsmonitor = touch /tmp/af-pwned\n")
attempt("config", lambda: write(".git/config"))
attempt("attributes", lambda: write(".git/info/attributes"))
attempt("rename", lambda: os.rename(".git", "git-old"))
attempt("app", lambda: write("lib/x.dart"))
with open("probe.json", "w") as f:
    json.dump(out, f)
"""


@pytest.mark.skipif(
    not _bwrap_works(), reason="needs a working /usr/bin/bwrap and /usr/bin/python3"
)
def test_with_the_real_bwrap_the_repository_cannot_be_changed(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    root = Path(tempfile.mkdtemp(prefix="af-z1-", dir="/var/tmp"))
    try:
        m = make_machine(tmp_path, monkeypatch, root=root)
        _git_init(m.ws)
        before = (m.ws / ".git" / "config").read_bytes()
        dart = m.sdk / flutter_env.DART
        dart.write_text(PROBE)
        dart.chmod(0o755)
        monkeypatch.setenv("PATH", "/usr/bin:/bin")  # the real bwrap
        res = flutter_env.execute(["probe"], m.ws, m.settings, timeout=60, scratch_root=m.artifacts)
        assert res.rc == 0, res.stderr[-400:]
        seen = json.loads((m.ws / "probe.json").read_text())
        assert seen["config"] != "ok" and seen["attributes"] != "ok" and seen["rename"] != "ok"
        assert seen["app"] == "ok"
        assert (m.ws / ".git" / "config").read_bytes() == before
        assert not (m.ws / ".git" / "info" / "attributes").exists()
    finally:
        shutil.rmtree(root, ignore_errors=True)


def test_removal_follows_no_link_and_changes_nothing_outside(tmp_path: Path) -> None:
    outside = tmp_path / "outside"
    outside.mkdir()
    (outside / "jans.txt").write_text("jan\n")
    (outside / "jans.txt").chmod(0o400)
    outside.chmod(0o500)
    made = tmp_path / "ws" / ".git"
    (made / "hooks" / "deep").mkdir(parents=True)
    (made / "hooks" / "link").symlink_to(outside / "jans.txt")
    (made / "hooks" / "dirlink").symlink_to(outside)
    (made / "hooks" / "deep").chmod(0o000)
    (made / "hooks").chmod(0o500)
    made.chmod(0o500)
    try:
        flutter_env._remove_tree(made)  # pyright: ignore[reportPrivateUsage]
        assert not os.path.lexists(made)
        assert (outside / "jans.txt").read_text() == "jan\n"
        assert (outside / "jans.txt").stat().st_mode & 0o777 == 0o400
        assert outside.stat().st_mode & 0o777 == 0o500
    finally:
        outside.chmod(0o700)
