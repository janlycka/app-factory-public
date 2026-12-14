"""Where the factory's Flutter lives and how every Flutter command runs (ADR-019 sections
4 and 5): the factory's own folder and its path rules, the Android SDK and the AVD, the
ready check, the sandbox argv and the environment inside it, and `run`, which starts one
command in its own process group with a timeout and capped output.

Every Flutter command (create, pub get, analyze, test, build) goes through
`sandbox_argv`, called through this module, so a switch-off plugin patches every caller
(`off_rule9_flutter_sandbox`, ADR-019 section 16). Inside the sandbox the SDK copy, the pub
cache (except for `pub get`) and the Android SDK are read-only; `bin/cache` is a tmpfs with
its folders bound back read-only and its small files copied in; the Flutter Gradle plugin
and each Android plugin package are per-command copies (spike F,
`docs/spikes/M16-flutter-sandbox.md`, and `engine/spikes/m16/sandbox.py`, whose argv this
module builds). No key, no data folder, no real `HOME` and no `adb-home` is ever bound.

`ready` runs no Flutter command: only `bwrap --ro-bind / / true` and file checks.
"""

import contextlib
import fcntl
import json
import os
import shutil
import signal
import stat
import subprocess
import tempfile
import threading
import time
from collections.abc import Iterator, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from app_factory import config
from app_factory.config import Settings

BWRAP_FALLBACK = Path("/usr/bin/bwrap")
RESOLV = Path("/etc/resolv.conf")
"""When this is a link, its target is bound read-only (ADR-019 section 5)."""
KVM = Path("/dev/kvm")
AVD = "factory-test"
AVD_HOME_DEFAULT = Path("~/.android/avd")
ANDROID_DEFAULT = Path("~/Android/Sdk")
SDK = "sdk"
HOME = "home"
ADB_HOME = "adb-home"
READY = "ready.json"
LOCK = "emulator.lock"
PUB_CACHE = ".pub-cache"
ACTIVE_ROOTS = "active_roots"
GRADLE_HOME = ".gradle"
VERSION_FILE = "bin/cache/flutter.version.json"
TOOL_PACKAGES = "packages/flutter_tools/.dart_tool/package_config.json"
SNAPSHOT = "flutter_tools.snapshot"
GRADLE_PLUGIN = "packages/flutter_tools/gradle"
DART = "bin/cache/dart-sdk/bin/dart"
PLUGINS_FILE = ".flutter-plugins-dependencies"
GIT = ".git"
FIXED_PATH = "/usr/bin:/bin"
LANG = "C.UTF-8"
PUB_HOSTED_URL = "https://pub.dev"
STDOUT_MAX = 16 << 20
STDERR_MAX = 1 << 20
READY_SECONDS = 10.0

MISSING_SANDBOX = "bubblewrap (bwrap) is not installed or not allowed"
MISSING_COPY = "run factory flutter setup"
MISSING_ANDROID = "Android SDK not found"
MISSING_AVD = f"Android emulator {AVD} not found"
MISSING_KVM = "the emulator needs /dev/kvm"
ARM64_ITEM = "arm64 warmed"
MISSING_ARM64 = "run factory flutter setup --refresh first"
OPTIONAL_ITEMS = frozenset({ARM64_ITEM})
"""Items `ready` leaves out: a phone install needs them (ADR-021 section 1), a run's
checks do not."""
PLUGIN_OUTSIDE = "pubspec: plugin outside the cache"


class PluginOutsideError(Exception):
    """An Android plugin's path in `.flutter-plugins-dependencies` is not a direct child of
    `<pub-cache>/hosted/pub.dev/` after resolving links (ADR-019 section 5)."""


# --- the factory's folder and the SDKs (section 4) ---


def flutter_home(settings: Settings) -> Path:
    return Path(settings.flutter_home).expanduser().absolute()


def sdk_dir(settings: Settings) -> Path:
    return flutter_home(settings) / SDK


def home_dir(settings: Settings) -> Path:
    """`HOME` for every Flutter command, bound read-write into the sandbox."""
    return flutter_home(settings) / HOME


def adb_home(settings: Settings) -> Path:
    """`HOME` for every `adb` and emulator command; never bound into the sandbox."""
    return flutter_home(settings) / ADB_HOME


def pub_cache(settings: Settings) -> Path:
    return home_dir(settings) / PUB_CACHE


def ready_path(settings: Settings) -> Path:
    return flutter_home(settings) / READY


def lock_path(settings: Settings) -> Path:
    return flutter_home(settings) / LOCK


def _env_path(name: str) -> Path | None:
    value = (os.environ.get(name) or "").strip()
    return Path(value).expanduser().absolute() if value else None


def android_sdk(settings: Settings) -> Path:
    """`FACTORY_ANDROID_HOME`, else `ANDROID_HOME`, else `ANDROID_SDK_ROOT`, else
    `~/Android/Sdk` (ADR-019 section 4.3). Not checked here."""
    if settings.android_home:
        return Path(settings.android_home).expanduser().absolute()
    for name in ("ANDROID_HOME", "ANDROID_SDK_ROOT"):
        found = _env_path(name)
        if found is not None:
            return found
    return ANDROID_DEFAULT.expanduser().absolute()


def avd_home() -> Path:
    """`ANDROID_AVD_HOME`, else `~/.android/avd`."""
    return _env_path("ANDROID_AVD_HOME") or AVD_HOME_DEFAULT.expanduser().absolute()


def adb_path(settings: Settings) -> Path:
    return android_sdk(settings) / "platform-tools" / "adb"


def emulator_path(settings: Settings) -> Path:
    return android_sdk(settings) / "emulator" / "emulator"


def _contains(outer: Path, inner: Path) -> bool:
    """True when `inner` is `outer` or lies inside it."""
    return inner == outer or inner.is_relative_to(outer)


def path_refusal(path: Path, settings: Settings) -> str | None:
    """Why `path` (the factory's Flutter folder or the Android SDK) breaks the path rules
    of ADR-019 section 4.1, or None: resolved, it must not be `/`, lie inside (or contain)
    the workspaces folder, or equal or contain the data folder, the repository root or
    `HOME`. Lying inside the data folder is allowed (`<data>/flutter` is the default)."""
    p = Path(os.path.realpath(path))
    if p == Path("/"):
        return "is /"
    workspaces = Path(os.path.realpath(settings.workspaces_dir))
    if _contains(workspaces, p) or _contains(p, workspaces):
        return "inside the workspaces folder"
    named = (
        ("the data folder", settings.data_dir),
        ("the App Factory repository", config.REPO_ROOT),
        ("HOME", Path.home()),
    )
    for name, other in named:
        if _contains(p, Path(os.path.realpath(other))):
            return f"equal to or containing {name}"
    return None


def find_bwrap() -> Path | None:
    """`bwrap` on the engine's `PATH`, else `/usr/bin/bwrap`, when executable."""
    found = shutil.which("bwrap")
    if found:
        return Path(found)
    if os.access(BWRAP_FALLBACK, os.X_OK):
        return BWRAP_FALLBACK
    return None


def _read_json(path: Path) -> Any:
    try:
        with open(path, encoding="utf-8") as f:
            return json.load(f)
    except (OSError, ValueError):
        return None


def framework_version(sdk: Path) -> str | None:
    """`frameworkVersion` of `<sdk>/bin/cache/flutter.version.json`, or None."""
    data = _read_json(sdk / VERSION_FILE)
    value = data.get("frameworkVersion") if isinstance(data, dict) else None
    return value if isinstance(value, str) and value else None


def read_ready(settings: Settings) -> dict[str, Any]:
    """`ready.json` (written last by setup), or `{}`."""
    data = _read_json(ready_path(settings))
    return data if isinstance(data, dict) else {}


def tool_packages_ok(settings: Settings) -> bool:
    """The copy's `packages/flutter_tools/.dart_tool/package_config.json` names the
    factory's pub cache and no other (spike F: a fresh copy still points into the source
    SDK's cache until setup's first tool run re-resolves it)."""
    data = _read_json(sdk_dir(settings) / TOOL_PACKAGES)
    if not isinstance(data, dict) or not isinstance(data.get("packages"), list):
        return False
    ours = os.path.realpath(pub_cache(settings))
    named = False
    for pkg in data["packages"]:
        uri = pkg.get("rootUri") if isinstance(pkg, dict) else None
        if not isinstance(uri, str) or not uri.startswith("file://"):
            continue
        path = uri[len("file://") :]
        if f"/{PUB_CACHE}/" not in path + "/":
            continue
        if not os.path.realpath(path).startswith(ours + "/"):
            return False
        named = True
    return named


def _sandbox_ok() -> bool:
    bwrap = find_bwrap()
    if bwrap is None:
        return False
    try:
        done = subprocess.run(
            [str(bwrap), "--ro-bind", "/", "/", "true"],
            env={"PATH": FIXED_PATH, "LANG": LANG},
            stdin=subprocess.DEVNULL,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            timeout=READY_SECONDS,
            check=False,
        )
    except (OSError, subprocess.SubprocessError):
        return False
    return done.returncode == 0


def ready_items(
    settings: Settings, framework: str | None = None, arm64: bool | None = None
) -> list[tuple[str, str | None]]:
    """Each item of the ready check (ADR-019 section 4.3) in order, with its missing words
    or None. `framework` and `arm64` stand in for `ready.json`'s version and arm64 warm
    build (setup checks before it writes the file). Runs no Flutter command."""
    items: list[tuple[str, str | None]] = []
    items.append(("sandbox", None if _sandbox_ok() else MISSING_SANDBOX))
    sdk = sdk_dir(settings)
    expected = framework if framework is not None else read_ready(settings).get("frameworkVersion")
    have = framework_version(sdk)
    copy_ok = (
        path_refusal(flutter_home(settings), settings) is None
        and have is not None
        and have == expected
        and tool_packages_ok(settings)
    )
    items.append(("Flutter copy", None if copy_ok else MISSING_COPY))
    android = android_sdk(settings)
    android_ok = (
        path_refusal(android, settings) is None
        and os.access(adb_path(settings), os.X_OK)
        and os.access(emulator_path(settings), os.X_OK)
    )
    items.append(("Android SDK", None if android_ok else MISSING_ANDROID))
    items.append(("AVD", None if (avd_home() / f"{AVD}.ini").is_file() else MISSING_AVD))
    items.append(("KVM", None if os.access(KVM, os.R_OK | os.W_OK) else MISSING_KVM))
    warmed = arm64 if arm64 is not None else read_ready(settings).get("arm64") is True
    items.append((ARM64_ITEM, None if warmed else MISSING_ARM64))
    return items


def ready(settings: Settings) -> list[str]:
    """The missing items' fixed words in order; empty means ready. The optional items
    ("arm64 warmed", ADR-021 section 1) are not counted: a run's checks build for the
    emulator only."""
    return [
        words
        for name, words in ready_items(settings)
        if words is not None and name not in OPTIONAL_ITEMS
    ]


# --- the sandbox (section 5) ---


@dataclass(frozen=True)
class Paths:
    """The SDK copy, the factory's home, its pub cache and the Android SDK, each resolved
    once (close-out N6): the binds, the environment and the argv all use these, so a link
    in `flutter_home` or the Android SDK's path never leaves a path inside the sandbox that
    no bind made."""

    sdk: Path
    home: Path
    pub: Path
    android: Path


def paths(settings: Settings) -> Paths:
    return Paths(
        sdk=Path(os.path.realpath(sdk_dir(settings))),
        home=Path(os.path.realpath(home_dir(settings))),
        pub=Path(os.path.realpath(pub_cache(settings))),
        android=Path(os.path.realpath(android_sdk(settings))),
    )


def sandbox_env(settings: Settings) -> dict[str, str]:
    """The environment inside the sandbox, set from nothing: no key, no `FACTORY_*`."""
    p = paths(settings)
    sdk = str(p.sdk)
    env = {
        "HOME": str(p.home),
        "PUB_CACHE": str(p.pub),
        "GRADLE_USER_HOME": str(p.home / GRADLE_HOME),
        "FLUTTER_ROOT": sdk,
        "ANDROID_HOME": str(p.android),
        "PATH": f"{sdk}/bin:{sdk}/bin/cache/dart-sdk/bin:{FIXED_PATH}",
        "LANG": LANG,
        "PUB_HOSTED_URL": PUB_HOSTED_URL,
        "FLUTTER_SUPPRESS_ANALYTICS": "true",
    }
    if settings.java_home:
        env["JAVA_HOME"] = str(settings.java_home)
    return env


def bare_argv(command: Sequence[str], settings: Settings, kind: str = "tool") -> list[str]:
    """The command without the sandbox: the tool's snapshot started by the SDK's `dart`
    (`kind="tool"`, as `bin/flutter`'s last line does), or the SDK's `dart` itself
    (`kind="dart"`, for `analyze`)."""
    sdk = paths(settings).sdk
    dart = str(sdk / DART)
    if kind == "dart":
        return [dart, "--suppress-analytics", *command]
    return [
        dart,
        f"--packages={sdk / TOOL_PACKAGES}",
        str(sdk / "bin" / "cache" / SNAPSHOT),
        "--suppress-analytics",
        *command,
    ]


def android_plugins(ws: Path) -> list[dict[str, str]]:
    """The Android plugins of `<ws>/.flutter-plugins-dependencies`: `name`, `path` (as
    written) and `version` (the path's last part after `<name>-`)."""
    data = _read_json(ws / PLUGINS_FILE)
    plugins = data.get("plugins") if isinstance(data, dict) else None
    android = plugins.get("android") if isinstance(plugins, dict) else None
    out: list[dict[str, str]] = []
    for p in android if isinstance(android, list) else []:
        if not isinstance(p, dict):
            continue
        name, path = str(p.get("name", "")), str(p.get("path", ""))
        base = Path(path.rstrip("/")).name
        version = base[len(name) + 1 :] if base.startswith(name + "-") else ""
        out.append({"name": name, "path": path, "version": version})
    return out


def _copy_tree(src: Path, dst: Path) -> None:
    """A per-command copy, links kept as links and modification times kept (so Gradle
    finds the plugin up to date)."""
    shutil.copytree(src, dst, symlinks=True)


def sandbox_argv(
    command: Sequence[str],
    ws: Path,
    settings: Settings,
    *,
    kind: str = "tool",
    net: bool = False,
    scratch: Path | None = None,
    fds: list[int] | None = None,
    setup: bool = False,
) -> list[str]:
    """The bwrap argv for one Flutter command in `ws` (ADR-019 section 5), in its order.

    `net` (`pub get` only): `--share-net` and the pub cache read-write. `setup` (`factory
    flutter setup` only): network, the SDK and the pub cache read-write, no tmpfs over
    `bin/cache` and no per-command copies. Otherwise `scratch` (a folder under the run's
    artifacts, never the workspace) receives the per-command copies of the Flutter Gradle
    plugin and of each Android plugin package, and `fds` receives the descriptors of the
    small `bin/cache` files copied in with `--file`; the caller closes them and removes
    `scratch` after the command. An Android plugin outside `<pub-cache>/hosted/pub.dev/`
    raises `PluginOutsideError` before anything is copied or started."""
    bwrap = find_bwrap() or BWRAP_FALLBACK
    p = paths(settings)
    sdk, home, pub, android = p.sdk, p.home, p.pub, p.android
    root = Path(os.path.realpath(ws))
    net = net or setup
    argv = [str(bwrap), "--unshare-all"]
    if net:
        argv.append("--share-net")
    argv += ["--die-with-parent", "--new-session", "--clearenv"]
    argv += ["--tmpfs", "/tmp", "--proc", "/proc", "--dev", "/dev"]
    argv += ["--ro-bind", "/usr", "/usr"]
    argv += ["--symlink", "usr/lib", "/lib", "--symlink", "usr/lib64", "/lib64"]
    argv += ["--symlink", "usr/bin", "/bin"]
    argv += ["--ro-bind", "/etc", "/etc"]
    if RESOLV.is_symlink():
        target = os.path.realpath(RESOLV)
        argv += ["--ro-bind", target, target]
    argv += ["--ro-bind", str(android), str(android)]
    argv += ["--bind" if setup else "--ro-bind", str(sdk), str(sdk)]
    argv += ["--bind", str(home), str(home)]
    argv += ["--bind" if net else "--ro-bind", str(pub), str(pub)]
    if not net:
        # `pub get --offline` in a folder pub has not seen writes `active_roots/<nn>` in the
        # cache and fails on a read-only one (exit 66, found by the planner's red-first
        # check after spike F): a tmpfs there, gone at exit. Its mount point must exist.
        roots = pub / ACTIVE_ROOTS
        roots.mkdir(exist_ok=True)
        argv += ["--tmpfs", str(roots)]
    if not setup:
        if scratch is None or fds is None:
            raise ValueError("sandbox: a scratch folder and a descriptor list are needed")
        hosted = pub / "hosted" / "pub.dev"
        plugins: list[Path] = []
        for p in android_plugins(root):
            resolved = Path(os.path.realpath(p["path"]))
            if resolved.parent != hosted or not resolved.is_dir():
                raise PluginOutsideError(PLUGIN_OUTSIDE)
            plugins.append(resolved)
        cache = sdk / "bin" / "cache"
        argv += ["--tmpfs", str(cache)]
        entries = sorted(os.listdir(cache))
        for name in entries:
            src = cache / name
            if src.is_symlink():
                continue
            if src.is_dir() or name == SNAPSHOT:
                argv += ["--ro-bind", str(src), str(src)]
        for name in entries:
            src = cache / name
            if src.is_symlink() or src.is_dir() or name == SNAPSHOT or not src.is_file():
                continue
            # --file copies the bytes into the tmpfs: writable and renamable (a bound file
            # cannot be the target of a rename: EBUSY, spike F).
            fd = os.open(src, os.O_RDONLY | os.O_NOFOLLOW)
            os.set_inheritable(fd, True)
            fds.append(fd)
            argv += ["--file", str(fd), str(src)]
        gradle = sdk / GRADLE_PLUGIN
        copy = scratch / "flutter_tools_gradle"
        _copy_tree(gradle, copy)
        argv += ["--bind", str(copy), str(gradle)]
        for path in plugins:
            dst = scratch / f"pub_{path.name}"
            _copy_tree(path, dst)
            argv += ["--bind", str(dst), str(path)]
    argv += ["--bind", str(root), str(root)]
    git = root / GIT
    if git.is_dir() and not git.is_symlink():
        # The engine runs git here outside the sandbox (deliver, intake): code in the
        # sandbox must not change the repository's config, hooks or attributes (close-out
        # B1, section 5).
        argv += ["--ro-bind", str(git), str(git)]
    argv += ["--chdir", str(root)]
    for key, value in sandbox_env(settings).items():
        argv += ["--setenv", key, value]
    argv.append("--")
    return argv + bare_argv(command, settings, kind)


# --- running one command ---


@dataclass
class Result:
    """One command's outcome. `stdout` and `stderr` are for parsing only: never stored."""

    rc: int | None
    stdout: str
    stderr: str
    seconds: float
    timed_out: bool = False
    refused: str | None = None
    """A fixed reason the command was not started (`pubspec: plugin outside the cache`)."""
    git_removed: bool = False
    """The command made a top-level `.git` in its folder, which was removed after it."""


def _reader(stream: Any, cap: int, out: list[bytes]) -> None:
    size = 0
    with contextlib.suppress(OSError, ValueError):
        while True:
            chunk = stream.read(65536)
            if not chunk:
                break
            if size < cap:
                out.append(chunk[: cap - size])
            size += len(chunk)


def _kill_group(pgid: int) -> None:
    with contextlib.suppress(OSError):
        os.killpg(pgid, signal.SIGKILL)


def run(
    argv: Sequence[str],
    *,
    cwd: Path,
    timeout: float,
    fds: Sequence[int] = (),
    env: dict[str, str] | None = None,
) -> Result:
    """Start `argv` in its own process group (from the calling thread, so bwrap's
    `--die-with-parent` follows it), read stdout up to 16 MiB and stderr up to 1 MiB, and
    kill the whole group at `timeout` (`timed_out`). A timeout of 0 or less starts
    nothing."""
    if timeout <= 0:
        return Result(None, "", "", 0.0, timed_out=True)
    started = time.monotonic()
    proc = subprocess.Popen(
        list(argv),
        cwd=str(cwd),
        env=env if env is not None else {"PATH": FIXED_PATH, "LANG": LANG},
        stdin=subprocess.DEVNULL,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        start_new_session=True,
        pass_fds=tuple(fds),
    )
    out: list[bytes] = []
    err: list[bytes] = []
    readers = [
        threading.Thread(target=_reader, args=(proc.stdout, STDOUT_MAX, out), daemon=True),
        threading.Thread(target=_reader, args=(proc.stderr, STDERR_MAX, err), daemon=True),
    ]
    for t in readers:
        t.start()
    timed_out = False
    try:
        proc.wait(timeout=timeout)
    except subprocess.TimeoutExpired:
        timed_out = True
    finally:
        _kill_group(proc.pid)  # whatever the command left in its group goes too
        with contextlib.suppress(subprocess.TimeoutExpired):
            proc.wait(timeout=5)
    for t in readers:
        t.join(timeout=2)
    for stream in (proc.stdout, proc.stderr):
        with contextlib.suppress(OSError):
            if stream is not None:
                stream.close()
    return Result(
        None if timed_out else proc.returncode,
        b"".join(out).decode("utf-8", errors="replace"),
        b"".join(err).decode("utf-8", errors="replace"),
        round(time.monotonic() - started, 2),
        timed_out=timed_out,
    )


def _remove_tree(path: Path) -> None:
    """Remove `path` (a link or file unlinked, never followed; a folder with everything in
    it, its folders made writable where code in the sandbox left them read-only; no link
    is ever followed and nothing outside `path` is changed)."""
    top = os.path.abspath(path)

    def writable(_fn: Any, failed: str, _exc: Any) -> None:
        parent = os.path.dirname(failed)
        if parent == top or parent.startswith(top + os.sep):
            with contextlib.suppress(OSError):
                os.chmod(parent, 0o700)  # a folder inside: rmtree follows no link
        if os.path.isdir(failed) and not os.path.islink(failed):
            if failed != top:
                _remove_tree(Path(failed))
        else:
            with contextlib.suppress(OSError):
                os.unlink(failed)

    if path.is_symlink() or not path.is_dir():
        with contextlib.suppress(FileNotFoundError):
            path.unlink()
        return
    with contextlib.suppress(OSError):
        os.chmod(path, 0o700)
    shutil.rmtree(path, onexc=writable)


GRADLE_PROPERTIES = "org.gradle.daemon=false\n"
GRADLE_INIT: tuple[str, ...] = ("init.d", "init.gradle", "init.gradle.kts")
"""What Gradle runs from `GRADLE_USER_HOME` on every build (init scripts), removed before
every sandboxed command (close-out S3)."""


BUILD_LOCK = "flutter-build.lock"
"""In the data folder: one sandboxed Flutter build at a time on the machine (ADR-021
section 1: a phone's arm64 build can meet another run's checks)."""
HOME_LOCK = "flutter-home.lock"
"""In the data folder: one reset of Gradle's home at a time."""
HOME_LOCK_SECONDS = 60.0
LOCK_POLL = 0.1


@contextlib.contextmanager
def machine_lock(settings: Settings, name: str, seconds: float) -> Iterator[bool]:
    """An exclusive `flock` on `<data>/<name>`, waited for up to `seconds`; yields whether
    it was got, and lets it go after."""
    path = Path(settings.data_dir) / name
    path.parent.mkdir(parents=True, exist_ok=True)
    fd = os.open(path, os.O_RDWR | os.O_CREAT | os.O_CLOEXEC | os.O_NOFOLLOW, 0o600)
    end = time.monotonic() + max(seconds, 0.0)
    got = False
    try:
        while True:
            try:
                fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
                got = True
                break
            except BlockingIOError:
                if time.monotonic() >= end:
                    break
                time.sleep(LOCK_POLL)
        yield got
    finally:
        if got:
            with contextlib.suppress(OSError):
                fcntl.flock(fd, fcntl.LOCK_UN)
        os.close(fd)


def reset_gradle_home(settings: Settings) -> None:
    """Before every sandboxed command and in setup (close-out S3): code in the sandbox can
    write `<flutter_home>/home`, so an init script or a `gradle.properties` (JVM arguments)
    it left would run in every later build, setup's networked one included. Removes
    `.gradle/init.d`, `init.gradle` and `init.gradle.kts` and writes `gradle.properties`
    afresh with the engine's content. Links are removed, never followed: a `.gradle` that
    is not a real folder is replaced by an empty one."""
    with machine_lock(settings, HOME_LOCK, HOME_LOCK_SECONDS):
        _reset_gradle_home(settings)


def _reset_gradle_home(settings: Settings) -> None:
    gradle = Path(os.path.realpath(home_dir(settings))) / GRADLE_HOME
    if os.path.lexists(gradle) and (gradle.is_symlink() or not gradle.is_dir()):
        _remove_tree(gradle)
    gradle.mkdir(parents=True, exist_ok=True)
    for name in (*GRADLE_INIT, "gradle.properties"):
        if os.path.lexists(gradle / name):
            _remove_tree(gradle / name)
    fd = os.open(
        gradle / "gradle.properties", os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW, 0o644
    )
    with os.fdopen(fd, "w", encoding="utf-8") as f:
        f.write(GRADLE_PROPERTIES)


def fresh_home(settings: Settings) -> None:
    """Setup's start (close-out S3): everything in `<flutter_home>/home` but the pub cache
    is removed (Gradle's caches and distributions, the tool's settings, `.android`), since
    code in earlier sandboxed commands could write there and setup's build has network and
    a writable SDK. The pub cache stays: only `pub get` writes it, and no builder code runs
    there."""
    home = Path(os.path.realpath(home_dir(settings)))
    if not home.is_dir():
        return
    keystore = _read_keystore(home)
    for entry in sorted(os.listdir(home)):
        if entry != PUB_CACHE:
            _remove_tree(home / entry)
    if keystore is not None:
        _write_keystore(home, keystore)


DEBUG_KEYSTORE = ".android/debug.keystore"
"""Kept across `fresh_home` (ADR-021 section 1): a new key signs the next debug build
differently, and `adb install -r` of it on a device fails."""
KEYSTORE_MAX = 1 << 20


def _read_keystore(home: Path) -> bytes | None:
    """The debug keystore's bytes: a regular file, reached without a link, else None."""
    if os.path.islink(home / ".android"):
        return None
    try:
        fd = os.open(home / DEBUG_KEYSTORE, os.O_RDONLY | os.O_NOFOLLOW | os.O_CLOEXEC)
    except OSError:
        return None
    try:
        if not stat.S_ISREG(os.fstat(fd).st_mode):
            return None
        data = os.read(fd, KEYSTORE_MAX + 1)
    finally:
        os.close(fd)
    return data if 0 < len(data) <= KEYSTORE_MAX else None


def _write_keystore(home: Path, data: bytes) -> None:
    (home / ".android").mkdir(mode=0o700, exist_ok=True)
    fd = os.open(home / DEBUG_KEYSTORE, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW, 0o600)
    with os.fdopen(fd, "wb") as f:
        f.write(data)


SCRATCH_PREFIX = "sandbox-"


def sweep_scratch(root: Path) -> int:
    """Remove every `sandbox-*` entry directly in `root` (a run's artifacts folder): the
    per-command copies an engine that was killed mid-command left (close-out N8). Called
    when no command of that run is running. Links are removed, never followed. The
    number removed."""
    try:
        names = sorted(os.listdir(root))
    except OSError:
        return 0
    n = 0
    for name in names:
        if name.startswith(SCRATCH_PREFIX):
            _remove_tree(root / name)
            n += 1
    return n


@contextlib.contextmanager
def scratch_folder(root: Path) -> Iterator[Path]:
    """A fresh folder for one command's copies under `root` (the run's artifacts), removed
    after the command whatever happened."""
    root.mkdir(parents=True, exist_ok=True)
    folder = Path(tempfile.mkdtemp(prefix=SCRATCH_PREFIX, dir=root))
    try:
        yield folder
    finally:
        shutil.rmtree(folder, ignore_errors=True)


def execute(
    command: Sequence[str],
    ws: Path,
    settings: Settings,
    *,
    timeout: float,
    scratch_root: Path,
    kind: str = "tool",
    net: bool = False,
) -> Result:
    """One Flutter command in the sandbox: the argv from `sandbox_argv` (through this
    module), its per-command copies under `scratch_root`, removed after. A top-level
    `.git` the command made is removed after it (`git_removed`): the engine runs git in the
    workspace outside the sandbox (close-out B1)."""
    git = Path(os.path.realpath(ws)) / GIT
    had_git = os.path.lexists(git)
    made = False
    reset_gradle_home(settings)
    with scratch_folder(scratch_root) as scratch:
        fds: list[int] = []
        try:
            try:
                argv = sandbox_argv(
                    command, ws, settings, kind=kind, net=net, scratch=scratch, fds=fds
                )
            except PluginOutsideError:
                return Result(None, "", "", 0.0, refused=PLUGIN_OUTSIDE)
            res = run(argv, cwd=ws, timeout=timeout, fds=fds)
        finally:
            for fd in fds:
                with contextlib.suppress(OSError):
                    os.close(fd)
            if not had_git and os.path.lexists(git):
                made = True
                _remove_tree(git)
    res.git_removed = made
    return res


def execute_setup(
    command: Sequence[str], ws: Path, settings: Settings, *, timeout: float, kind: str = "tool"
) -> Result:
    """One command of `factory flutter setup`: network, the SDK and the pub cache writable,
    no per-command copies (setup runs no builder code)."""
    reset_gradle_home(settings)
    argv = sandbox_argv(command, ws, settings, kind=kind, setup=True)
    return run(argv, cwd=ws, timeout=timeout)


# --- `factory flutter setup` (section 4.2) ---

SKELETON = "setup-skeleton"
BASE_WARM_PACKAGES = ("shared_preferences", "path_provider")
WARM_PACKAGES = (
    *BASE_WARM_PACKAGES,
    "url_launcher",
    "share_plus",
    "mobile_scanner",
    "image_picker",
    "sqflite",
)


class SetupError(Exception):
    """Setup cannot go on; the message is fixed words, never tool output."""


def _sdk_ok(root: Path) -> bool:
    return (root / "bin" / "flutter").is_file() and (root / VERSION_FILE).is_file()


def source_sdk(settings: Settings) -> Path | None:
    """The SDK setup copies (ADR-019 section 4.2): `FACTORY_FLUTTER_SDK` (only that one when
    set), else the resolved `flutter` on the engine's `PATH` (its root, two folders up),
    else `~/development/flutter`, else `~/flutter`. It must hold `bin/flutter` and
    `bin/cache/flutter.version.json`; None when none does."""
    if settings.flutter_sdk:
        named = Path(settings.flutter_sdk).expanduser().absolute()
        return named if _sdk_ok(named) else None
    candidates: list[Path] = []
    found = shutil.which("flutter")
    if found:
        candidates.append(Path(os.path.realpath(found)).parents[1])
    candidates += [Path.home() / "development" / "flutter", Path.home() / "flutter"]
    for c in candidates:
        if _sdk_ok(c):
            return c
    return None


def _setup_step(result: Result, what: str) -> None:
    if result.rc != 0:
        raise SetupError(f"setup: {what} " + ("timed out" if result.timed_out else "failed"))


def _plain(argv: list[str], settings: Settings, cwd: Path, timeout: float) -> Result:
    """A command outside the sandbox with the sandbox's environment (the factory's
    `HOME`): only the analytics switches, which run no builder code."""
    return run(argv, cwd=cwd, timeout=timeout, env=sandbox_env(settings))


def _warm_packages(skel: Path, settings: Settings, say: Any) -> list[str]:
    """Warm the required pair together, then keep each optional package that builds."""
    import yaml

    from app_factory import flutter_checks  # imports this module

    pubspec = skel / "pubspec.yaml"
    doc = yaml.safe_load(pubspec.read_text(encoding="utf-8")) or {}
    deps = doc.get("dependencies") or {}
    doc["dependencies"] = deps
    timeouts = flutter_checks.TIMEOUTS

    def warm() -> None:
        pubspec.write_text(yaml.safe_dump(doc, sort_keys=False), encoding="utf-8")
        say("pub get (network)")
        _setup_step(
            execute_setup(flutter_checks.PUB_GET, skel, settings, timeout=timeouts["pub_get"]),
            "pub get",
        )
        say("a warm build (up to 30 minutes)")
        _setup_step(
            execute_setup(flutter_checks.BUILD, skel, settings, timeout=timeouts["setup_build"]),
            "the warm build",
        )

    warmed: list[str] = list(BASE_WARM_PACKAGES)
    for name in warmed:
        deps.setdefault(name, "any")
    warm()

    # A failed build can leave the candidate in pub's resolution and its generated
    # Android registrant. Restore the last working inputs for the next --no-pub build.
    resolved = (
        pubspec,
        skel / "pubspec.lock",
        skel / ".dart_tool/package_config.json",
        skel / ".dart_tool/package_graph.json",
        skel / PLUGINS_FILE,
        skel / "android/app/src/main/java/io/flutter/plugins/GeneratedPluginRegistrant.java",
    )
    for name in WARM_PACKAGES[len(BASE_WARM_PACKAGES) :]:
        before = {path: path.read_bytes() if path.exists() else None for path in resolved}
        deps[name] = "any"
        say(f"warming {name}")
        try:
            warm()
        except SetupError as exc:
            del deps[name]
            for path, data in before.items():
                if data is None:
                    path.unlink(missing_ok=True)
                else:
                    path.parent.mkdir(parents=True, exist_ok=True)
                    path.write_bytes(data)
            say(f"dropped {name}: {str(exc).removeprefix('setup: ')}")
        else:
            warmed.append(name)
    return warmed


def setup(settings: Settings, refresh: bool, say: Any) -> None:
    """`factory flutter setup` (ADR-019 section 4.2), by hand, network on: copy the SDK,
    turn analytics off in the factory's home, write `gradle.properties`, warm the pub and
    Gradle caches with a skeleton and the warm packages, build once more for arm64,
    print the ready list, and write `ready.json` last. Raises `SetupError`."""
    import yaml

    from app_factory import flutter_checks, flutter_target  # they import this module

    src = source_sdk(settings)
    if src is None:
        raise SetupError("setup: no Flutter SDK found (set FACTORY_FLUTTER_SDK)")
    fh = flutter_home(settings)
    reason = path_refusal(fh, settings)
    if reason is not None:
        raise SetupError(f"setup: the Flutter folder breaks the path rules ({reason})")
    sdk = sdk_dir(settings)
    if Path(os.path.realpath(src)) == Path(os.path.realpath(sdk)):
        raise SetupError("setup: the source SDK is the factory's own copy")
    if os.path.lexists(sdk) and not refresh:
        raise SetupError("setup: the copy exists (use --refresh to make it again)")
    fh.mkdir(parents=True, exist_ok=True)
    with contextlib.suppress(FileNotFoundError):
        ready_path(settings).unlink()
    if os.path.lexists(sdk):
        shutil.rmtree(sdk)
    say(f"copying the Flutter SDK from {src}")
    copied = run(["cp", "-a", str(src), str(sdk)], cwd=fh, timeout=1800)
    _setup_step(copied, "the copy")
    home = home_dir(settings)
    fresh_home(settings)
    (home / GRADLE_HOME).mkdir(parents=True, exist_ok=True)
    pub_cache(settings).mkdir(parents=True, exist_ok=True)
    adb_home(settings).mkdir(parents=True, exist_ok=True)
    _setup_step(
        _plain([str(sdk / "bin" / "flutter"), "config", "--no-analytics"], settings, fh, 120),
        "analytics",
    )
    _setup_step(
        _plain([str(sdk / "bin" / "dart"), "--disable-analytics"], settings, fh, 120), "analytics"
    )
    reset_gradle_home(settings)
    skel = fh / SKELETON
    if os.path.lexists(skel):
        shutil.rmtree(skel)
    skel.mkdir()
    try:
        timeouts = flutter_checks.TIMEOUTS
        say("making a skeleton app")
        _setup_step(
            execute_setup(list(flutter_checks.CREATE), skel, settings, timeout=timeouts["create"]),
            "create",
        )
        for rel in flutter_checks.CREATE_REMOVE:
            target = skel / rel
            if target.is_dir() and not target.is_symlink():
                shutil.rmtree(target)
            elif os.path.lexists(target):
                target.unlink()
        flutter_target.write_file(skel, "lib/main.dart", flutter_target.MAIN_DART)
        warmed = _warm_packages(skel, settings, say)
        plugins = [{"name": p["name"], "version": p["version"]} for p in android_plugins(skel)]
        lock = yaml.safe_load((skel / "pubspec.lock").read_text(encoding="utf-8")) or {}
        packages = {
            str(k): str(v.get("version", ""))
            for k, v in (lock.get("packages") or {}).items()
            if isinstance(v, dict)
        }
        say("an arm64 warm build (up to 30 minutes)")
        result = execute_setup(
            flutter_checks.BUILD_ARM64, skel, settings, timeout=timeouts["setup_build"]
        )
        arm64 = result.rc == 0
        if not arm64:
            short_reason = "timed out" if result.timed_out else f"exit code {result.rc}"
            say(f"arm64 warm build failed: {short_reason}")
    finally:
        shutil.rmtree(skel, ignore_errors=True)
    version = framework_version(sdk)
    for name, words in ready_items(settings, framework=version, arm64=arm64):
        say(f"ok       {name}" if words is None else f"missing  {name}: {words}")
    ready = {
        "frameworkVersion": version,
        "date": time.strftime("%Y-%m-%d"),
        "packages": packages,
        "android_plugins": plugins,
        "warm": warmed,
        "arm64": arm64,
    }
    ready_path(settings).write_text(json.dumps(ready, indent=2) + "\n", encoding="utf-8")
    say(f"wrote {READY}")
