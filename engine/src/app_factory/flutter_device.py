"""The emulator for `emulator-run` (ADR-019 section 8): one at a time on the machine, the
factory's own `adb` server, the guard that lets only the factory's own emulator be changed,
the app's install and first frame, and the stop in `finally`.

Engine code outside the sandbox: no builder code runs here (the app runs inside the
emulator's virtual machine). Every `adb` and emulator command gets the allow-listed
environment of `device_env` (`HOME=<flutter_home>/adb-home`, the factory's server port
5137, never Jan's 5037). Every `adb` argv to a device is made by `adb_argv`, which refuses
an empty serial, so no command goes to "the only device". `require_emulator` is called
through this module right after boot and again before install and start, so a switch-off
plugin patches every caller (`off_rule1_emulator_only`, ADR-019 section 16).

The steps follow spike F's `engine/spikes/m16/emu.py` (`docs/spikes/M16-flutter-sandbox.md`
section 7), with the guard, the lock and the stop added.
"""

import atexit
import contextlib
import fcntl
import json
import logging
import os
import re
import secrets
import signal
import stat
import subprocess
import threading
import time
import zlib
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from app_factory import flutter_env, flutter_target
from app_factory.config import Settings

SERIAL = "emulator-5584"
PORT = "5584"
ADB_SERVER_PORT = "5137"
MARK_VAR = "FACTORY_EMULATOR_MARK"
PROGRESS = "emulator-current.json"
ACTIVITY_CLASS = f"{flutter_target.NAMESPACE}.MainActivity"
"""Every phone app's `MainActivity` (ADR-029: the namespace is the same in every app)."""


def activity(package: str) -> str:
    """The launch component of the app with application id `package` (ADR-029):
    `<package>/<NAMESPACE>.MainActivity`."""
    return f"{package}/{ACTIVITY_CLASS}"


APK = "build/app/outputs/flutter-apk/app-debug.apk"
START_FLAGS: tuple[str, ...] = (
    "-no-window",
    "-no-audio",
    "-no-snapshot-save",
    "-no-boot-anim",
    "-gpu",
    "swiftshader_indirect",
    "-feature",
    "-Vulkan",
)
"""Spike F: with the default GPU (host Vulkan on llvmpipe) the emulator dies when a Flutter
app starts; these flags are required."""
DEMO_FLAGS: tuple[str, ...] = tuple(f for f in START_FLAGS if f != "-no-window")
"""The demo start (ADR-021 section 1): the check's flags with a window."""
DISPLAY_VARS: tuple[str, ...] = ("DISPLAY", "WAYLAND_DISPLAY", "XDG_RUNTIME_DIR", "XAUTHORITY")
"""What the demo start adds to `device_env` (widens ADR-019 section 8.1, demo only)."""
DEMO_SECONDS = 900.0
"""The demo's start, boot, install and launch together."""
LAUNCHER = "android.intent.category.LAUNCHER"
HIDE_ERROR_DIALOGS: tuple[str, ...] = (
    "shell",
    "settings",
    "put",
    "global",
    "hide_error_dialogs",
    "1",
)
"""`emulator-run` sets it before the install (fix of 11 December, run
`r-20261211-bec15a`)."""
PNG_SIGNATURE = b"\x89PNG\r\n\x1a\n"
SHOT_MAX = 10_000_000
SHOT_TRIES = 30
SHOT_PAUSE = 1.0
BOOT_POLL = 1.0
LOCK_POLL = 0.2
KILL_WAIT = 10.0
ADB_SECONDS = 30.0
"""Any other `adb` command (getprop, airplane mode, uninstall, `emu`), capped by the time
left."""
SCAN_PASSES = 20
SCAN_PAUSE = 0.1
_SERIAL_RE = re.compile(r"^emulator-\d+\Z")

BUSY = "emulator busy"
PORT_IN_USE = "emulator port in use"
NOT_STARTED = "emulator did not start"
NOT_EMULATOR = "not an emulator"
CRASHED = "crashed"
BLANK = "blank screen"
UNSETTLED = "screen did not settle"
MOVING = "moving screen: last shot kept"
"""An information detail on a passed `emulator-run` (close-out S8)."""
MOVING_SHOTS = 3
DID_NOT_START = "did not start"
AIRPLANE = "airplane mode not on"
TIMEOUT = "timeout"
INSTALL_FAILED = "install failed"
APK_NOT_THE_APP = flutter_target.APK_NOT_THE_APP
APP_NOT_STARTED = "installed, but the app did not start"
"""An install that went through and a start that did not: the app is on the device
(the install is recorded as done), it only has to be opened by hand."""
AIRPLANE_OFF_FAILED = "demo emulator: airplane mode could not be turned off"
"""Logged, not fatal: the demo then runs offline."""
RECOVER_LOCK_SECONDS = 5.0
"""How long a check waits for the emulator lock before recovering its own folder."""

log = logging.getLogger(__name__)
SIGNED_OLDER = "signed with an older key: uninstall the factory app on the device first"
INCOMPATIBLE = "INSTALL_FAILED_UPDATE_INCOMPATIBLE"


class NotAnEmulatorError(Exception):
    """The device is not the factory's own emulator (ADR-019 section 8.2)."""


class _Fail(Exception):
    def __init__(self, detail: str) -> None:
        super().__init__(detail)
        self.detail = detail


@dataclass
class Session:
    """One `emulator-run`: what it started and holds."""

    settings: Settings
    env: dict[str, str]
    mark: str
    artifacts: Path
    deadline: float
    started: str = ""
    """The serial this session started (empty before the start)."""
    serial: str = ""
    """The serial its commands go to."""
    proc: subprocess.Popen[bytes] | None = None
    pgid: int | None = None
    lock_fd: int | None = None
    qemu_prop: str | None = None
    facts: dict[str, Any] = field(default_factory=dict)

    @property
    def adb(self) -> Path:
        return flutter_env.adb_path(self.settings)

    @property
    def progress(self) -> Path:
        return self.artifacts / PROGRESS

    def left(self) -> float:
        return self.deadline - time.monotonic()


def device_env(settings: Settings, mark: str) -> dict[str, str]:
    """Exactly the allow-listed environment for `adb` and the emulator (ADR-019 8.1)."""
    return {
        "HOME": str(flutter_env.adb_home(settings)),
        "ANDROID_ADB_SERVER_PORT": ADB_SERVER_PORT,
        "ADB_USB": "0",
        "ADB_MDNS": "0",
        "ANDROID_AVD_HOME": str(flutter_env.avd_home()),
        "ANDROID_HOME": str(flutter_env.android_sdk(settings)),
        "PATH": flutter_env.FIXED_PATH,
        "LANG": flutter_env.LANG,
        MARK_VAR: mark,
    }


def demo_env(settings: Settings, mark: str) -> dict[str, str]:
    """The demo emulator's environment (ADR-021 section 1): exactly `device_env` plus those
    of `DISPLAY_VARS` the engine has, so the window can open."""
    env = device_env(settings, mark)
    for name in DISPLAY_VARS:
        value = os.environ.get(name)
        if value:
            env[name] = value
    return env


def adb_argv(serial: str, *fixed: str, adb: Path) -> list[str]:
    """`adb -s <serial> <fixed...>`; an empty serial is refused, so no command ever goes to
    "the only device"."""
    if not serial:
        raise ValueError("adb: a serial is required")
    return [str(adb), "-s", serial, *fixed]


def server_argv(*fixed: str, adb: Path) -> list[str]:
    """A command to the factory's own server, not to a device: `devices` or
    `kill-server` only."""
    if fixed not in (("devices",), ("kill-server",)):
        raise ValueError("adb: only devices and kill-server go to the server")
    return [str(adb), *fixed]


def _call(
    argv: list[str], env: dict[str, str], cwd: Path, timeout: float, *, errors: bool = False
) -> tuple[int | None, bytes]:
    """Run one command in its own group; at `timeout` the group is killed (rc None).
    With `errors`, stderr is read too (after stdout): `adb install` says why it failed
    only there."""
    if timeout <= 0:
        return None, b""
    proc = subprocess.Popen(
        argv,
        env=env,
        cwd=str(cwd),
        stdin=subprocess.DEVNULL,
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT if errors else subprocess.DEVNULL,
        start_new_session=True,
    )
    try:
        out, _ = proc.communicate(timeout=timeout)
    except subprocess.TimeoutExpired:
        with contextlib.suppress(OSError):
            os.killpg(proc.pid, signal.SIGKILL)
        with contextlib.suppress(subprocess.TimeoutExpired, OSError, ValueError):
            proc.communicate(timeout=5)
        return None, b""
    return proc.returncode, out[: SHOT_MAX + 1]


def _adb(
    s: Session, *fixed: str, seconds: float = ADB_SECONDS, errors: bool = False
) -> tuple[int | None, bytes]:
    argv = adb_argv(s.serial, *fixed, adb=s.adb)
    return _call(
        argv, s.env, flutter_env.adb_home(s.settings), min(seconds, s.left()), errors=errors
    )


def _server(s: Session, *fixed: str) -> tuple[int | None, bytes]:
    argv = server_argv(*fixed, adb=s.adb)
    return _call(
        argv, s.env, flutter_env.adb_home(s.settings), min(ADB_SECONDS, max(s.left(), 5.0))
    )


def _text(data: bytes) -> str:
    return data.decode("utf-8", errors="replace").strip()


def _listed(devices: bytes) -> list[str]:
    """The serials of `adb devices` (the lines after the header)."""
    out: list[str] = []
    for line in _text(devices).splitlines():
        parts = line.split()
        if parts and not line.startswith("List of devices") and not line.startswith("*"):
            out.append(parts[0])
    return out


# --- the guard (section 8.2) ---


def require_emulator(session: Session) -> None:
    """All three must hold, else `NotAnEmulatorError`: the serial is the one this session
    started and matches `emulator-<n>`; `ro.kernel.qemu` or `ro.boot.qemu` is `1`; `emu avd
    name` gives `factory-test` on its first line. Only reads the device. Called through
    this module (a switch-off plugin patches it)."""
    serial = session.serial
    if not serial or serial != session.started or not _SERIAL_RE.match(serial):
        raise NotAnEmulatorError(NOT_EMULATOR)
    prop = None
    for name in ("ro.kernel.qemu", "ro.boot.qemu"):
        rc, out = _adb(session, "shell", "getprop", name)
        if rc == 0 and _text(out) == "1":
            prop = name
            break
    if prop is None:
        raise NotAnEmulatorError(NOT_EMULATOR)
    rc, out = _adb(session, "emu", "avd", "name")
    lines = _text(out).splitlines()
    if rc != 0 or not lines or lines[0].strip() != flutter_env.AVD:
        raise NotAnEmulatorError(NOT_EMULATOR)
    session.qemu_prop = prop


# --- screenshots ---


def is_png(data: bytes) -> bool:
    return data.startswith(PNG_SIGNATURE) and len(data) <= SHOT_MAX


def flat(png: bytes) -> bool:
    """True when every pixel of the PNG has the same colour; also True for a PNG this
    reader cannot decode (8-bit grey, grey-alpha, RGB or RGBA, not interlaced), so such an
    image never counts as a first frame. Ported from spike F's `engine/spikes/m16/emu.py`
    (`flat`)."""
    try:
        return _flat(png)
    except (ValueError, KeyError, IndexError, zlib.error):
        return True


def _flat(png: bytes) -> bool:
    if not png.startswith(PNG_SIGNATURE):
        raise ValueError("not a PNG")
    pos, idat = 8, b""
    w = h = bpp = 0
    while pos + 8 <= len(png):
        ln = int.from_bytes(png[pos : pos + 4], "big")
        typ = png[pos + 4 : pos + 8]
        data = png[pos + 8 : pos + 8 + ln]
        if typ == b"IHDR":
            w, h = int.from_bytes(data[:4], "big"), int.from_bytes(data[4:8], "big")
            depth, ctype, interlace = data[8], data[9], data[12]
            if depth != 8 or interlace != 0:
                raise ValueError("unsupported PNG")
            bpp = {0: 1, 2: 3, 4: 2, 6: 4}[ctype]
        elif typ == b"IDAT":
            idat += data
        elif typ == b"IEND":
            break
        pos += 12 + ln
    if not w or not h:
        raise ValueError("no image")
    raw = zlib.decompress(idat)
    stride = w * bpp
    prev = bytearray(stride)
    first: bytes | None = None
    for y in range(h):
        f = raw[y * (stride + 1)]
        line = bytearray(raw[y * (stride + 1) + 1 : (y + 1) * (stride + 1)])
        if len(line) != stride:
            raise ValueError("short PNG")
        for i in range(stride):
            a = line[i - bpp] if i >= bpp else 0
            b = prev[i]
            c = prev[i - bpp] if i >= bpp else 0
            if f == 1:
                line[i] = (line[i] + a) & 255
            elif f == 2:
                line[i] = (line[i] + b) & 255
            elif f == 3:
                line[i] = (line[i] + (a + b) // 2) & 255
            elif f == 4:
                p = a + b - c
                pa, pb, pc = abs(p - a), abs(p - b), abs(p - c)
                line[i] = (line[i] + (a if pa <= pb and pa <= pc else b if pb <= pc else c)) & 255
        if first is None:
            first = bytes(line[:bpp])
        if bytes(line) != first * w:
            return False
        prev = line
    return True


# --- processes ---

_LIVE: set[int] = set()
_SESSIONS: dict[int, Session] = {}
_DEMOS: list[subprocess.Popen[bytes]] = []
"""The demo emulators this engine started, only so their `Popen` objects stay referenced;
never stopped from here (`recover_all` stops them by their mark)."""
_LIVE_LOCK = threading.Lock()


def _marked(mark: str) -> list[int]:
    """Live processes (not this one) whose environment holds `FACTORY_EMULATOR_MARK=<mark>`
    (the same scan as `outside_builder._marked`, for this mark's variable)."""
    needle = f"{MARK_VAR}={mark}".encode() + b"\0"
    me = os.getpid()
    found: list[int] = []
    for entry in Path("/proc").iterdir():
        if not entry.name.isdigit() or int(entry.name) == me:
            continue
        try:
            data = (entry / "environ").read_bytes()
        except OSError:
            continue
        if b"\0" + needle in b"\0" + data + b"\0":
            found.append(int(entry.name))
    return found


def reap_marked(mark: str) -> int:
    """SIGKILL every process carrying the mark, pass after pass until one finds none."""
    killed: set[int] = set()
    for _ in range(SCAN_PASSES):
        pids = _marked(mark)
        if not pids:
            break
        for pid in pids:
            with contextlib.suppress(OSError):
                os.kill(pid, signal.SIGKILL)
            killed.add(pid)
        time.sleep(SCAN_PAUSE)
    return len(killed)


def _members(pgid: int) -> list[int]:
    out: list[int] = []
    for entry in Path("/proc").iterdir():
        if not entry.name.isdigit():
            continue
        try:
            raw = (entry / "stat").read_text()
        except OSError:
            continue
        fields = raw[raw.rfind(")") + 2 :].split()
        if len(fields) > 2 and fields[2] == str(pgid):
            out.append(int(entry.name))
    return out


def group_is_ours(pgid: int, mark: str) -> bool:
    """True when a member of group `pgid` carries the mark (after a reboot the number may
    belong to someone else)."""
    needle = f"{MARK_VAR}={mark}".encode() + b"\0"
    for pid in _members(pgid):
        try:
            data = (Path("/proc") / str(pid) / "environ").read_bytes()
        except OSError:
            continue
        if b"\0" + needle in b"\0" + data + b"\0":
            return True
    return False


def _write_progress(path: Path, data: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + ".tmp")
    tmp.write_text(json.dumps(data), encoding="utf-8")
    os.replace(tmp, path)


def recover(artifacts: Path) -> bool:
    """A leftover progress file (an engine that died during `emulator-run`): its group is
    killed only if a member carries its mark (ADR-017 section 4.5); the file is removed.
    True when a group was signalled."""
    path = artifacts / PROGRESS
    if not path.exists():
        return False
    signalled = False
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        data = {}
    pgid, mark = data.get("pgid"), data.get("mark")
    if isinstance(pgid, int) and pgid > 1 and isinstance(mark, str) and mark:
        if group_is_ours(pgid, mark):
            with contextlib.suppress(OSError):
                os.killpg(pgid, signal.SIGKILL)
            signalled = True
        reap_marked(mark)
    with contextlib.suppress(OSError):
        path.unlink()
    return signalled


def recover_locked(settings: Settings, artifacts: Path) -> bool:
    """`recover(artifacts)` with the machine-wide emulator lock held, so a demo or a check
    that is starting is never taken for a dead engine's. Waits at most
    `RECOVER_LOCK_SECONDS`; without the lock nothing is done (the next `emulator_run`
    holds it and runs `recover_all`). True when a group was signalled."""
    s = Session(
        settings=settings,
        env={},
        mark="",
        artifacts=artifacts,
        deadline=time.monotonic() + RECOVER_LOCK_SECONDS,
    )
    if not _lock(s, RECOVER_LOCK_SECONDS):
        return False
    try:
        return recover(artifacts)
    finally:
        _unlock(s)


def recover_all(settings: Settings) -> int:
    """Every `<artifacts_dir>/*/emulator-current.json` (close-out S2), each as `recover`.
    Called only while the machine-wide lock is held: then no live session owns any of
    them, so each is an engine's that died, whichever run it was. Links are not
    followed. The number of groups signalled."""
    root = Path(settings.artifacts_dir)
    try:
        entries = sorted(os.scandir(root), key=lambda e: e.name)
    except OSError:
        return 0
    n = 0
    for entry in entries:
        if entry.is_dir(follow_symlinks=False) and os.path.lexists(Path(entry.path) / PROGRESS):
            n += int(recover(Path(entry.path)))
    return n


# --- the run (sections 8.1, 8.3, 8.4) ---


def _lock(s: Session, seconds: float) -> bool:
    path = flutter_env.lock_path(s.settings)
    path.parent.mkdir(parents=True, exist_ok=True)
    fd = os.open(path, os.O_RDWR | os.O_CREAT | os.O_CLOEXEC, 0o600)
    end = time.monotonic() + max(seconds, 0.0)
    while True:
        try:
            fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            if time.monotonic() >= end:
                os.close(fd)
                return False
            time.sleep(LOCK_POLL)
            continue
        s.lock_fd = fd
        return True


def _start(s: Session, *, demo: bool = False) -> None:
    """The start (ADR-019 section 8.1). A check session is in `_SESSIONS` (stopped at
    exit); the demo (ADR-021 section 1) starts with a window and is not: it stays open
    after the engine exits, found again by its mark."""
    emulator = flutter_env.emulator_path(s.settings)
    flags = DEMO_FLAGS if demo else START_FLAGS
    argv = [str(emulator), "-avd", flutter_env.AVD, "-port", PORT, *flags]
    _write_progress(s.progress, {"mark": s.mark})
    s.started = s.serial = SERIAL
    s.proc = subprocess.Popen(
        argv,
        env=s.env,
        cwd=str(flutter_env.adb_home(s.settings)),
        stdin=subprocess.DEVNULL,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
        start_new_session=True,
    )
    s.pgid = s.proc.pid
    with _LIVE_LOCK:
        if demo:
            _DEMOS[:] = [p for p in _DEMOS if p.poll() is None] + [s.proc]
        else:
            _SESSIONS[id(s)] = s
    _write_progress(s.progress, {"mark": s.mark, "pid": s.proc.pid, "pgid": s.pgid})


def _boot(s: Session) -> float:
    started = time.monotonic()
    end = started + min(_timeout("emulator_boot"), s.left())
    rc, _ = _call(
        adb_argv(s.serial, "wait-for-device", adb=s.adb),
        s.env,
        flutter_env.adb_home(s.settings),
        end - time.monotonic(),
    )
    if rc != 0:
        raise _Fail(NOT_STARTED)
    while time.monotonic() < end:
        rc, out = _call(
            adb_argv(s.serial, "shell", "getprop", "sys.boot_completed", adb=s.adb),
            s.env,
            flutter_env.adb_home(s.settings),
            min(ADB_SECONDS, end - time.monotonic()),
        )
        if rc == 0 and _text(out) == "1":
            return round(time.monotonic() - started, 1)
        if s.proc is not None and s.proc.poll() is not None:
            break
        time.sleep(BOOT_POLL)
    raise _Fail(NOT_STARTED)


def _timeout(name: str) -> float:
    """`flutter_checks.TIMEOUTS[name]`, read at call time."""
    from app_factory import flutter_checks  # flutter_checks imports this module

    return float(flutter_checks.TIMEOUTS[name])


def _apk(ws: Path) -> Path:
    root = Path(os.path.realpath(ws))
    path = root / APK
    try:
        info = path.lstat()
    except OSError:
        raise _Fail(DID_NOT_START) from None
    if not stat.S_ISREG(info.st_mode) or Path(os.path.realpath(path)) != path:
        raise _Fail(DID_NOT_START)
    return path


def airplane(s: Session) -> None:
    """Airplane mode on, then read back: the enable must exit 0 and `settings get global
    airplane_mode_on` must print `1`, else `_Fail(AIRPLANE)` before anything is installed
    (close-out S1)."""
    rc, _ = _adb(s, "shell", "cmd", "connectivity", "airplane-mode", "enable")
    if rc != 0:
        raise _Fail(AIRPLANE)
    rc, out = _adb(s, "shell", "settings", "get", "global", "airplane_mode_on")
    if rc != 0 or _text(out) != "1":
        raise _Fail(AIRPLANE)


def launched(out: str) -> bool:
    """True when `am start -W` started the activity: no `Error` line and a `Status: ok`
    or `Status: timeout` line. A timeout means only that Android stopped waiting for the
    launch (about 10 s); the app goes on starting, and the first frame and the process
    check decide. Run `r-20261211-bec15a` failed all three rounds on a cold start of
    12.7 s on a loaded machine (`Status: timeout`, exit 0)."""
    lines = [line.strip() for line in out.splitlines()]
    if any(line.startswith("Error") for line in lines):
        return False
    return "Status: ok" in lines or "Status: timeout" in lines


def _first_frame(s: Session, end: float) -> tuple[bytes | None, str]:
    """Screenshots every second until two consecutive ones are identical and not a single
    flat colour (spike F: one non-flat screenshot can catch the fade-in): the second one,
    no detail. At the cap (30 shots or `end`), an animated first screen (close-out S8): the
    last `MOVING_SHOTS` or more shots all non-flat keeps the last one, with the detail
    `MOVING`; otherwise None, with `blank screen` when no shot was non-flat and `UNSETTLED`
    when some were."""
    prev: bytes | None = None
    last: bytes | None = None
    trailing = 0
    seen = False
    for _ in range(SHOT_TRIES):
        left = end - time.monotonic()
        if left <= 0:
            break
        rc, png = _adb(s, "exec-out", "screencap", "-p", seconds=min(_timeout("screenshot"), left))
        good = rc == 0 and is_png(png) and not flat(png)
        if good and prev is not None and png == prev:
            return png, ""
        if good:
            last, trailing, seen = png, trailing + 1, True
        else:
            trailing = 0
        prev = png if good else None
        time.sleep(min(SHOT_PAUSE, max(end - time.monotonic(), 0.0)))
    if trailing >= MOVING_SHOTS and last is not None:
        return last, MOVING
    return None, UNSETTLED if seen else BLANK


def _unlock(s: Session) -> None:
    if s.lock_fd is not None:
        with contextlib.suppress(OSError):
            fcntl.flock(s.lock_fd, fcntl.LOCK_UN)
        with contextlib.suppress(OSError):
            os.close(s.lock_fd)
        s.lock_fd = None


def stop(s: Session) -> None:
    """Whatever happened: `emu kill`, wait up to 10 s, kill the group (always: spike F saw
    `emu kill` leave it alive), the mark scan, `adb kill-server` on the factory's port,
    remove the progress file, release the lock."""
    if s.proc is not None:
        with contextlib.suppress(OSError, ValueError):
            _call(
                adb_argv(s.started, "emu", "kill", adb=s.adb),
                s.env,
                flutter_env.adb_home(s.settings),
                ADB_SECONDS,
            )
        with contextlib.suppress(subprocess.TimeoutExpired):
            s.proc.wait(timeout=KILL_WAIT)
        if s.pgid is not None:
            with contextlib.suppress(OSError):
                os.killpg(s.pgid, signal.SIGKILL)
        with contextlib.suppress(subprocess.TimeoutExpired):
            s.proc.wait(timeout=KILL_WAIT)
    reap_marked(s.mark)
    if s.lock_fd is not None:
        with contextlib.suppress(OSError, ValueError):
            _call(
                server_argv("kill-server", adb=s.adb),
                s.env,
                flutter_env.adb_home(s.settings),
                ADB_SECONDS,
            )
    with contextlib.suppress(OSError):
        s.progress.unlink()
    with _LIVE_LOCK:
        _SESSIONS.pop(id(s), None)
    _unlock(s)
    s.proc = None


def stop_all() -> None:
    """Stop every live session (registered with `atexit`)."""
    with _LIVE_LOCK:
        live = list(_SESSIONS.values())
    for s in live:
        stop(s)


atexit.register(stop_all)


def emulator_run(
    ws: Path,
    settings: Settings,
    artifacts: Path,
    data_dir: Path,
    round_no: int,
    seconds_left: float,
    *,
    package: str | None,
) -> dict[str, Any]:
    """`emulator-run` (ADR-019 section 8): `passed`, `detail`, `seconds`, `screenshot` (a
    path relative to `data_dir`, or None) and `emulator` (`serial`, `boot_seconds`,
    `qemu_prop`). Nothing raw from `adb` or the emulator is returned. `package` is the
    app's application id (ADR-029): the APK must declare it (`APK_NOT_THE_APP` else);
    it is uninstalled first, then installed, started and checked. None (an evaluation):
    the APK's own package, else the shared id."""
    started = time.monotonic()
    adb_home = flutter_env.adb_home(settings)
    adb_home.mkdir(parents=True, exist_ok=True)
    mark = secrets.token_hex(8)
    s = Session(
        settings=settings,
        env=device_env(settings, mark),
        mark=mark,
        artifacts=artifacts,
        deadline=started + seconds_left,
    )
    shot: str | None = None
    boot_seconds: float | None = None
    try:
        if not _lock(s, min(_timeout("emulator_lock"), s.left())):
            raise _Fail(BUSY)
        recover_all(settings)  # with the lock held, every progress file is a dead engine's
        rc, out = _server(s, "devices")
        if SERIAL in _listed(out):
            raise _Fail(PORT_IN_USE)
        _start(s)
        boot_seconds = _boot(s)
        require_emulator(s)
        airplane(s)
        # No "isn't responding" dialog over the app: under load System UI can miss its
        # start-up at boot, and its dialog was what the first frame kept. Android then
        # stops a hung app instead (`crashed`). Kept on the device; a failure is ignored.
        _adb(s, *HIDE_ERROR_DIALOGS)
        apk = _apk(ws)
        declared = flutter_target.apk_package(apk)
        if package is None:
            package = declared or flutter_target.LEGACY_APPLICATION_ID
        elif declared != package:
            raise _Fail(APK_NOT_THE_APP)
        if not flutter_target.valid_package(package):
            raise _Fail(APK_NOT_THE_APP)
        _adb(s, "uninstall", flutter_target.adb_package(package))  # a failure is ignored
        require_emulator(s)
        rc, _ = _adb(s, "install", "-r", str(apk), seconds=_timeout("install"))
        if rc != 0:
            raise _Fail(DID_NOT_START)
        require_emulator(s)
        end = time.monotonic() + min(_timeout("start"), s.left())
        rc, out = _adb(
            s,
            "shell",
            "am",
            "start",
            "-W",
            "-n",
            activity(flutter_target.adb_package(package)),
            seconds=end - time.monotonic(),
        )
        if rc != 0 or not launched(_text(out)):
            raise _Fail(DID_NOT_START)
        png, note = _first_frame(s, end)
        rc, out = _adb(s, "shell", "pidof", flutter_target.adb_package(package))
        if rc != 0 or not _text(out):
            raise _Fail(CRASHED)
        if png is None:
            raise _Fail(note)
        artifacts.mkdir(parents=True, exist_ok=True)
        path = artifacts / f"screenshot-r{round_no}.png"
        path.write_bytes(png)
        shot = path.relative_to(data_dir).as_posix()
        detail, passed = note, True
    except NotAnEmulatorError:
        detail, passed = NOT_EMULATOR, False
    except _Fail as exc:
        detail, passed = exc.detail, False
    finally:
        stop(s)
    if not passed and s.left() <= 0 and detail not in (BUSY, PORT_IN_USE, NOT_EMULATOR):
        detail = TIMEOUT
    return {
        "passed": passed,
        "detail": detail,
        "seconds": round(time.monotonic() - started, 1),
        "screenshot": shot,
        "emulator": {
            "serial": s.started or None,
            "boot_seconds": boot_seconds,
            "qemu_prop": s.qemu_prop,
        },
    }


def demo_install(
    settings: Settings,
    artifacts: Path,
    apk: Path,
    seconds: float = DEMO_SECONDS,
    *,
    package: str,
) -> str:
    """Install `apk` (the checks' x86_64 copy in the run's artifacts) on the factory's
    emulator for a demo (ADR-021 section 1): "ok" or a fixed reason.

    The machine-wide lock is taken at once or the answer is `emulator busy`. With it held,
    `recover_all` stops every leftover emulator, an earlier demo included (a second install
    restarts the demo). The demo starts with a window (`DEMO_FLAGS`, `demo_env`), boots,
    passes the guard, turns airplane mode off (an online demo works), installs and starts
    the app with `monkey`. Then the lock is let go and the emulator keeps running: not in
    `_SESSIONS`, not stopped at exit; its progress file and mark let the next check's
    `recover_all` stop it. A failure stops it as a check session is stopped."""
    adb_home = flutter_env.adb_home(settings)
    adb_home.mkdir(parents=True, exist_ok=True)
    mark = secrets.token_hex(8)
    s = Session(
        settings=settings,
        env=demo_env(settings, mark),
        mark=mark,
        artifacts=artifacts,
        deadline=time.monotonic() + min(seconds, DEMO_SECONDS),
    )
    if not flutter_target.valid_package(package) or flutter_target.apk_package(apk) != package:
        return APK_NOT_THE_APP  # the APK, not the Gradle text, is what gets installed
    if not _lock(s, 0.0):
        return BUSY
    running = False
    try:
        recover_all(settings)  # with the lock held: an earlier demo or a dead engine's
        _rc, out = _server(s, "devices")
        if SERIAL in _listed(out):
            raise _Fail(PORT_IN_USE)
        _start(s, demo=True)
        _boot(s)
        require_emulator(s)
        rc, _ = _adb(s, "shell", "cmd", "connectivity", "airplane-mode", "disable")
        if rc != 0:
            log.warning(AIRPLANE_OFF_FAILED)
        require_emulator(s)
        rc, out = _adb(s, "install", "-r", str(apk), seconds=_timeout("install"), errors=True)
        if rc != 0 and INCOMPATIBLE in _text(out):
            # The factory's own emulator is its test device (the checks uninstall there
            # too): an app signed with an earlier setup's key is replaced, once.
            urc, _ = _adb(s, "uninstall", flutter_target.adb_package(package))
            if urc != 0:
                raise _Fail(SIGNED_OLDER)
            require_emulator(s)
            rc, out = _adb(s, "install", "-r", str(apk), seconds=_timeout("install"), errors=True)
        if rc != 0:
            raise _Fail(SIGNED_OLDER if INCOMPATIBLE in _text(out) else INSTALL_FAILED)
        require_emulator(s)
        running = True  # installed: the demo keeps running whatever the start does
        try:
            rc, _ = _adb(
                s, "shell", "monkey", "-p", flutter_target.adb_package(package), "-c", LAUNCHER, "1"
            )
        except (OSError, ValueError, subprocess.SubprocessError):
            rc = None
        return "ok" if rc == 0 else APP_NOT_STARTED
    except NotAnEmulatorError:
        return NOT_EMULATOR
    except _Fail as exc:
        return exc.detail
    finally:
        if running:
            _unlock(s)
        else:
            stop(s)
