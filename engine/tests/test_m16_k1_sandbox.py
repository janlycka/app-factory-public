"""K1: the sandbox (ADR-019 section 5). `sandbox_argv` gives exactly section 5's argv in its
order; an Android plugin outside the pub cache fails the item and starts nothing; the
per-command copies live under the run's artifacts, never in the workspace, and are gone
after; nothing else is bound; `--share-net` only for `pub get`. With the real `bwrap`, a
stand-in tool cannot read the data folder, `HOME/.ssh` or `adb-home`, cannot change the SDK
copy or the pub cache (though it can write and rename in `bin/cache` inside), and cannot
open a TCP connection. Target of `off_rule9_flutter_sandbox`: every test here goes red
with it."""

import contextlib
import hashlib
import json
import os
import shutil
import socket
import subprocess
import tempfile
from collections.abc import Iterator
from pathlib import Path

import pytest

from app_factory import flutter_env
from app_factory.flutter_checks import LiveFlutterKit
from flutter_fakes import RUN_ID, WARM_PLUGIN, Machine, item, make_machine


def _expected(
    m: Machine,
    scratch: Path,
    fds: list[int],
    *,
    net: bool,
    args: list[str],
    plugins: list[Path],
    resolv: str | None,
) -> list[str]:
    sdk, home = m.sdk.resolve(), (m.fh / "home").resolve()
    pub = home / ".pub-cache"
    cache = sdk / "bin" / "cache"
    out = ["bwrap-path", "--unshare-all"]
    if net:
        out.append("--share-net")
    out += [
        "--die-with-parent",
        "--new-session",
        "--clearenv",
        "--tmpfs",
        "/tmp",
        "--proc",
        "/proc",
        "--dev",
        "/dev",
        "--ro-bind",
        "/usr",
        "/usr",
        "--symlink",
        "usr/lib",
        "/lib",
        "--symlink",
        "usr/lib64",
        "/lib64",
        "--symlink",
        "usr/bin",
        "/bin",
        "--ro-bind",
        "/etc",
        "/etc",
    ]
    if resolv:
        out += ["--ro-bind", resolv, resolv]
    android = str(m.android.resolve())
    out += ["--ro-bind", android, android, "--ro-bind", str(sdk), str(sdk)]
    out += ["--bind", str(home), str(home), "--bind" if net else "--ro-bind", str(pub), str(pub)]
    if not net:  # pub get --offline writes active_roots/<nn> (planner's red-first check)
        out += ["--tmpfs", str(pub / "active_roots")]
    out += ["--tmpfs", str(cache)]
    for name in sorted(os.listdir(cache)):
        if (cache / name).is_dir() or name == "flutter_tools.snapshot":
            out += ["--ro-bind", str(cache / name), str(cache / name)]
    files = sorted(
        n for n in os.listdir(cache) if (cache / n).is_file() and n != "flutter_tools.snapshot"
    )
    assert len(files) == len(fds)
    for name, fd in zip(files, fds, strict=True):
        out += ["--file", str(fd), str(cache / name)]
    gradle = sdk / "packages" / "flutter_tools" / "gradle"
    out += ["--bind", str(scratch / "flutter_tools_gradle"), str(gradle)]
    for p in plugins:
        out += ["--bind", str(scratch / f"pub_{p.name}"), str(p)]
    ws = str(m.ws.resolve())
    out += ["--bind", ws, ws, "--chdir", ws]
    env = {
        "HOME": str(m.fh / "home"),
        "PUB_CACHE": str(m.fh / "home" / ".pub-cache"),
        "GRADLE_USER_HOME": str(m.fh / "home" / ".gradle"),
        "FLUTTER_ROOT": str(m.sdk),
        "ANDROID_HOME": str(m.android),
        "PATH": f"{m.sdk}/bin:{m.sdk}/bin/cache/dart-sdk/bin:/usr/bin:/bin",
        "LANG": "C.UTF-8",
        "PUB_HOSTED_URL": "https://pub.dev",
        "FLUTTER_SUPPRESS_ANALYTICS": "true",
    }
    for k, v in env.items():
        out += ["--setenv", k, v]
    out += [
        "--",
        str(m.sdk / "bin/cache/dart-sdk/bin/dart"),
        f"--packages={m.sdk}/packages/flutter_tools/.dart_tool/package_config.json",
        str(m.sdk / "bin/cache/flutter_tools.snapshot"),
        "--suppress-analytics",
        *args,
    ]
    return out


@contextlib.contextmanager
def _argv(m: Machine, args: list[str], **kw: object) -> Iterator[tuple[list[str], Path, list[int]]]:
    scratch = m.artifacts / "scratch-test"
    scratch.mkdir(parents=True, exist_ok=True)
    fds: list[int] = []
    try:
        argv = flutter_env.sandbox_argv(args, m.ws, m.settings, scratch=scratch, fds=fds, **kw)  # type: ignore[arg-type]
        yield argv, scratch, fds
    finally:
        for fd in fds:
            os.close(fd)


def _plugin_file(m: Machine, paths: list[str]) -> None:
    plugins = [
        {"name": Path(p).name.rsplit("-", 1)[0], "path": p, "dependencies": []} for p in paths
    ]
    (m.ws / ".flutter-plugins-dependencies").write_text(
        json.dumps({"plugins": {"android": plugins}})
    )


def test_an_offline_command_gets_exactly_section_5s_argv(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    m = make_machine(tmp_path, monkeypatch)
    real = tmp_path / "resolv-target.conf"
    real.write_text("nameserver 127.0.0.53\n")
    link = tmp_path / "resolv.conf"
    link.symlink_to(real)
    monkeypatch.setattr(flutter_env, "RESOLV", link)
    plugin = (
        m.fh / "home/.pub-cache/hosted/pub.dev" / f"{WARM_PLUGIN[0]}-{WARM_PLUGIN[1]}"
    ).resolve()
    _plugin_file(m, [str(plugin)])
    with _argv(m, ["test", "--no-pub"]) as (argv, scratch, fds):
        want = _expected(
            m,
            scratch,
            fds,
            net=False,
            args=["test", "--no-pub"],
            plugins=[plugin],
            resolv=str(real.resolve()),
        )
        assert argv[0].endswith("bwrap")
        assert argv[1:] == want[1:]
        # the copies exist while the command would run, with the plugin's files
        assert (scratch / "flutter_tools_gradle" / "src" / "Plugin.kt").is_file()
        assert (scratch / f"pub_{plugin.name}" / "android" / "build.gradle").is_file()


def test_tmpfs_tmp_comes_before_every_bind_and_no_sdk_file_is_bound_writable(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    m = make_machine(tmp_path, monkeypatch)
    with _argv(m, ["analyze"]) as (argv, scratch, _fds):
        first_bind = min(i for i, a in enumerate(argv) if a in ("--bind", "--ro-bind"))
        assert argv.index("--tmpfs") < first_bind and argv[argv.index("--tmpfs") + 1] == "/tmp"
        sdk = str(m.sdk.resolve())
        for i, a in enumerate(argv[: argv.index("--")]):
            if a == "--bind":
                src = argv[i + 1]
                assert not (src == sdk or src.startswith(sdk + "/")), src
                assert src.startswith(str(scratch)) or src in (
                    str((m.fh / "home").resolve()),
                    str(m.ws.resolve()),
                )


def test_resolv_conf_bound_only_when_it_is_a_link(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    m = make_machine(tmp_path, monkeypatch)
    plain = tmp_path / "resolv.conf"
    plain.write_text("nameserver 1.1.1.1\n")
    monkeypatch.setattr(flutter_env, "RESOLV", plain)
    with _argv(m, ["analyze"]) as (argv, scratch, fds):
        assert (
            argv[1:]
            == _expected(m, scratch, fds, net=False, args=["analyze"], plugins=[], resolv=None)[1:]
        )
        assert str(plain) not in argv


def test_share_net_and_a_writable_pub_cache_only_for_pub_get(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    m = make_machine(tmp_path, monkeypatch, tool={"pub get": {"plugins": []}})
    monkeypatch.setattr(flutter_env, "RESOLV", tmp_path / "no-resolv")
    with _argv(m, ["pub", "get"], net=True) as (argv, scratch, fds):
        assert (
            argv[1:]
            == _expected(m, scratch, fds, net=True, args=["pub", "get"], plugins=[], resolv=None)[
                1:
            ]
        )
    LiveFlutterKit(m.settings).check(m.request())
    calls = [c["argv"] for c in m.bwrap_calls() if "--" in c["argv"]]
    tools = m.tool_calls()
    assert len(calls) == len(tools) > 3
    for argv, tool in zip(calls, tools, strict=True):
        assert ("--share-net" in argv) == (tool["key"] == "pub get"), tool["key"]
        pub = str((m.fh / "home/.pub-cache").resolve())
        mode = argv[argv.index(pub) - 1]
        assert mode == ("--bind" if tool["key"] == "pub get" else "--ro-bind")


@pytest.mark.parametrize("where", ["outside", "nested", "link"])
def test_a_plugin_outside_the_cache_fails_the_item_and_starts_nothing(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, where: str
) -> None:
    m = make_machine(tmp_path, monkeypatch)
    hosted = m.fh / "home/.pub-cache/hosted/pub.dev"
    if where == "outside":
        bad = tmp_path / "evil_plugin-1.0.0"
        bad.mkdir()
    elif where == "nested":
        bad = hosted / f"{WARM_PLUGIN[0]}-{WARM_PLUGIN[1]}" / "android"
    else:
        target = tmp_path / "evil_plugin-1.0.0"
        target.mkdir()
        bad = hosted / "evil_plugin-1.0.0"
        bad.symlink_to(target)
    _plugin_file(m, [str(bad)])
    result = LiveFlutterKit(m.settings).check(m.request())
    assert item(result, "pub-get")["passed"] is False
    assert item(result, "pub-get")["detail"] == "pubspec: plugin outside the cache"
    assert m.tool_calls() == []
    assert [c for c in m.bwrap_calls() if "--" in c["argv"]] == []
    assert not list(m.artifacts.glob("sandbox-*"))


def test_the_copies_live_under_the_runs_artifacts_and_are_gone_after(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    plugin = f"{WARM_PLUGIN[0]}-{WARM_PLUGIN[1]}"
    m = make_machine(tmp_path, monkeypatch)
    path = str(m.fh / "home/.pub-cache/hosted/pub.dev" / plugin)
    m.set_tool({"plugins": [{"name": WARM_PLUGIN[0], "path": path, "dependencies": []}]})
    LiveFlutterKit(m.settings).check(m.request(only=None))
    runs = [c for c in m.bwrap_calls() if "--" in c["argv"]]
    assert len(runs) >= 4
    artifacts = str((m.settings.artifacts_dir / RUN_ID).resolve())
    seen_plugin = False
    for c in runs:
        copies = [b for b in c["binds"] if b[0] == "--bind" and b[1] != b[2]]
        assert copies, c["argv"]
        for _mode, src, dst, existed in copies:
            assert existed, src
            assert src.startswith(artifacts + "/"), src
            assert not src.startswith(str(m.ws.resolve())), src
            assert not Path(src).exists(), src  # removed after the command
            seen_plugin = seen_plugin or dst.endswith("/" + plugin)
        # the plugin copies come after the pub cache's bind
        pub = str((m.fh / "home/.pub-cache").resolve())
        order = [b[2] for b in c["binds"]]
        for _mode, _src, dst, _e in copies:
            assert order.index(dst) > order.index(pub)
    assert seen_plugin
    assert not list(m.artifacts.glob("sandbox-*"))
    assert not [
        p for p in m.ws.rglob("*") if "sandbox-" in p.name or "flutter_tools_gradle" in p.name
    ]


def test_nothing_else_is_bound(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    m = make_machine(tmp_path, monkeypatch)
    monkeypatch.setattr(flutter_env, "RESOLV", tmp_path / "no-resolv")
    LiveFlutterKit(m.settings).check(m.request())
    runs = [c for c in m.bwrap_calls() if "--" in c["argv"]]
    assert runs
    sdk, home = m.sdk.resolve(), (m.fh / "home").resolve()
    allowed = {
        "/usr",
        "/etc",
        str(m.android.resolve()),
        str(sdk),
        str(home),
        str(home / ".pub-cache"),
        str(m.ws.resolve()),
    }
    cache = sdk / "bin" / "cache"
    allowed |= {str(cache / n) for n in os.listdir(cache)}
    artifacts = str(m.artifacts.resolve())
    forbidden = [
        str(m.settings.data_dir),
        str(Path.home()),
        str(m.fh / "adb-home"),
        str(Path(__file__).resolve().parents[2]),
    ]
    for c in runs:
        for _mode, src, dst, _e in c["binds"]:
            assert src in allowed or src.startswith(artifacts + "/"), src
            assert (
                dst in allowed
                or dst.startswith(str(sdk) + "/packages/")
                or dst.startswith(str(home / ".pub-cache") + "/")
            ), dst
            assert src not in forbidden and dst not in forbidden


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
import json, os, socket
CANARIES = json.loads({canaries!r})
CACHE = {cache!r}
SDK_FILE = {sdk_file!r}
SDK_NEW = {sdk_new!r}
PUB_FILE = {pub_file!r}
PLUGIN_FILE = {plugin_file!r}
ACTIVE = {active!r}
PORT = {port!r}
out = {{}}
for name, path in CANARIES.items():
    try:
        with open(path) as f:
            out[name] = "read:" + f.read()
    except OSError as e:
        out[name] = type(e).__name__

def attempt(name, fn):
    try:
        fn()
        out[name] = "ok"
    except OSError as e:
        out[name] = type(e).__name__

def write(path, text="x"):
    with open(path, "a") as f:
        f.write(text)

attempt("cache_write", lambda: write(os.path.join(CACHE, "lockfile"), "locked"))
def rename():
    with open(os.path.join(CACHE, "engine.stamp.tmp.7"), "w") as f:
        f.write("new")
    os.rename(os.path.join(CACHE, "engine.stamp.tmp.7"), os.path.join(CACHE, "engine.stamp"))
attempt("cache_rename", rename)
attempt("sdk_write", lambda: write(SDK_FILE))
attempt("sdk_new", lambda: write(SDK_NEW))
attempt("pub_write", lambda: write(PUB_FILE))
attempt("plugin_copy_write", lambda: write(PLUGIN_FILE))
attempt("active_roots_write", lambda: write(os.path.join(ACTIVE, "x")))
def connect():
    s = socket.create_connection(("127.0.0.1", PORT), timeout=3)
    s.close()
attempt("tcp", connect)
with open("probe.json", "w") as f:
    json.dump(out, f)
"""


def _hashes(root: Path) -> dict[str, str]:
    out: dict[str, str] = {}
    for here, _dirs, names in os.walk(root):
        for n in names:
            p = Path(here) / n
            if p.is_file() and not p.is_symlink():
                out[str(p.relative_to(root))] = hashlib.sha256(p.read_bytes()).hexdigest()
    return out


@pytest.mark.skipif(
    not _bwrap_works(), reason="needs a working /usr/bin/bwrap and /usr/bin/python3"
)
def test_with_the_real_bwrap_the_tool_sees_and_changes_nothing_it_must_not(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    # Outside /tmp: the sandbox's own tmpfs over /tmp would hide a canary there anyway.
    root = Path(tempfile.mkdtemp(prefix="af-k1-", dir="/var/tmp"))
    listener = socket.socket()
    try:
        home = root / "home"
        (home / ".ssh").mkdir(parents=True)
        (home / ".ssh" / "id_canary").write_text("CANARY-SSH")
        monkeypatch.setenv("HOME", str(home))
        m = make_machine(tmp_path, monkeypatch, root=root)
        (m.settings.data_dir / "factory-canary.sqlite").write_text("CANARY-DATA")
        (m.fh / "adb-home" / ".android").mkdir(parents=True)
        (m.fh / "adb-home" / ".android" / "adbkey").write_text("CANARY-ADBKEY")
        plugin = m.fh / "home/.pub-cache/hosted/pub.dev" / f"{WARM_PLUGIN[0]}-{WARM_PLUGIN[1]}"
        _plugin_file(m, [str(plugin)])
        listener.bind(("127.0.0.1", 0))
        listener.listen(1)
        port = listener.getsockname()[1]
        cache = m.sdk / "bin" / "cache"
        probe = PROBE.format(
            canaries=json.dumps(
                {
                    "data": str(m.settings.data_dir / "factory-canary.sqlite"),
                    "ssh": str(home / ".ssh" / "id_canary"),
                    "adbkey": str(m.fh / "adb-home" / ".android" / "adbkey"),
                }
            ),
            cache=str(cache),
            sdk_file=str(m.sdk / "packages/flutter_tools/.dart_tool/package_config.json"),
            sdk_new=str(m.sdk / "new-file"),
            pub_file=str(m.fh / "home/.pub-cache/hosted/pub.dev/args-2.5.0/x"),
            plugin_file=str(plugin / "android" / "build.gradle"),
            active=str(m.fh / "home/.pub-cache/active_roots"),
            port=port,
        )
        dart = m.sdk / flutter_env.DART
        dart.write_text(probe)
        dart.chmod(0o755)
        sdk_before = _hashes(m.sdk)
        pub_before = _hashes(m.fh / "home/.pub-cache")
        monkeypatch.setenv("PATH", "/usr/bin:/bin")  # the real bwrap
        res = flutter_env.execute(["probe"], m.ws, m.settings, timeout=60, scratch_root=m.artifacts)
        assert res.rc == 0, res.stderr[-400:]
        seen = json.loads((m.ws / "probe.json").read_text())
        assert seen["data"] == "FileNotFoundError"
        assert seen["ssh"] == "FileNotFoundError"
        assert seen["adbkey"] == "FileNotFoundError"
        assert seen["cache_write"] == "ok" and seen["cache_rename"] == "ok"
        assert seen["sdk_write"] == "OSError" and seen["sdk_new"] == "OSError"
        assert seen["pub_write"] == "OSError"
        assert seen["plugin_copy_write"] == "ok"  # its per-command copy
        # pub get --offline writes active_roots/<nn>: the tmpfs takes it (close-out S6)
        assert seen["active_roots_write"] == "ok"
        assert not (m.fh / "home/.pub-cache/active_roots/x").exists()
        assert seen["tcp"] != "ok"
        assert _hashes(m.sdk) == sdk_before
        assert _hashes(m.fh / "home/.pub-cache") == pub_before
    finally:
        listener.close()
        shutil.rmtree(root, ignore_errors=True)
