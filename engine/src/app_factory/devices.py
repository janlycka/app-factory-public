"""Try a built phone app on a device (ADR-021 section 1): the devices that can take it,
Wi-Fi connect, the arm64 debug build, the APK copies in the run's artifacts, and the
install with its own approval (hard rule 1).

Two kinds of device:

- **the factory's emulator** `factory-test`, listed when the ready list is green. An
  install starts it with a window (`flutter_device.demo_install`) on the factory's own
  `adb` server, and installs the checks' x86_64 APK copied as `apk-x86_64.apk` (built on
  request, as a phone's, when the checks kept none that matches);
- **devices of the user's own `adb`** (USB or wireless debugging): the `adb` of the user's
  Android SDK (`$ANDROID_HOME/platform-tools/adb`, else `adb` on `PATH`), resolved and
  refused if `flutter_env.path_refusal` refuses it, run with an allow-listed environment
  (the real `HOME`, a fixed `PATH`, `LANG`; no `ANDROID_ADB_SERVER_PORT`, no key). It
  never talks to the factory's server (port 5137, `adb-home`). A phone gets an arm64
  debug APK built on request in the ADR-019 sandbox, offline, copied as `apk-arm64.apk`.

Every `adb` argv is fixed (hard rule 3); the serial is one from the last listing and the
Wi-Fi host a checked private IPv4 address. `install` calls
`runner.require_install_approval` through its module, so `off_rule1_install` patches it.
The record keeps a device's sha256, never its serial.
"""

from __future__ import annotations

import contextlib
import hashlib
import hmac
import ipaddress
import os
import re
import secrets
import shutil
import signal
import stat
import subprocess
import threading
import time
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Any, Literal, cast

from app_factory import (
    flutter_device,
    flutter_env,
    flutter_target,
    icons,
    nodes,
    outside_builder,
    pitch,
    runner,
)
from app_factory.config import Settings
from app_factory.errors import DeviceRefusedError
from app_factory.record import Record

FACTORY_ID = "factory-test"
"""The factory's emulator in the listing (it runs as `flutter_device.SERIAL`)."""
SERIAL_RE = re.compile(r"^[A-Za-z0-9._:-]+\Z")
MDNS_SUFFIX = "._adb-tls-connect._tcp"
_EMULATOR_RE = re.compile(r"^emulator-\d+\Z")
MODEL_CHARS = 60
LINE_CHARS = 160
PRIVATE_NETS = tuple(
    ipaddress.IPv4Network(n) for n in ("10.0.0.0/8", "172.16.0.0/12", "192.168.0.0/16")
)
_DOTTED_QUAD = re.compile(r"^(0|[1-9][0-9]{0,2})(\.(0|[1-9][0-9]{0,2})){3}\Z")

ARM64_BUILD: tuple[str, ...] = (
    "build",
    "apk",
    "--debug",
    "--no-pub",
    "--target-platform",
    "android-arm64",
)
"""A phone's debug build (ADR-021 section 1): in the sandbox, offline."""
GETPROP: tuple[str, ...] = ("shell", "getprop", "ro.serialno")
ArchName = Literal["x86_64", "arm64"]
APK_NAMES: dict[str, str] = {"x86_64": "apk-x86_64.apk", "arm64": "apk-arm64.apk"}
SHA_SUFFIX = ".sha256"

LIST_SECONDS = 15.0
CONNECT_SECONDS = 20.0
INSTALL_SECONDS = 300.0
"""A phone over Wi-Fi takes longer than the emulator's 120 s."""
LAUNCH_SECONDS = 30.0
INSTALL_TOTAL_SECONDS = 23 * 60.0
"""One deadline for a whole install (identity, listing, build, install, launch), below
the desktop's 25-minute wait."""

# --- fixed reasons (ADR-021 section 1), shown as sent ---

NOT_LISTED = "device not in the list: press Refresh"
NOT_INSTALLABLE = "the run is neither waiting at the result approval nor delivered"
NOT_PHONE_APP = "only a phone app can be installed on a device"
CHANGED = "the app changed since delivery"
NO_ARM64 = flutter_env.MISSING_ARM64
INSTALL_RUNNING = "an install is already running"
BAD_ADDRESS = "a private IPv4 address and a port, like 192.168.1.20:5555"
NO_ADB = "adb not found: install the Android SDK platform tools"
NOT_CONNECTED = "could not connect"
UNAUTHORIZED = "device unauthorized: allow USB debugging on the phone"
NOT_FOUND = "device not found"
INSTALL_FAILED = flutter_device.INSTALL_FAILED
BUILD_FAILED = "build failed"
APK_CHANGED = "the APK changed after its build"
SIGNED_OLDER = flutter_device.SIGNED_OLDER
INCOMPATIBLE = flutter_device.INCOMPATIBLE
BUSY = flutter_device.BUSY
TOO_LONG = "the install took too long"
INSTALL_ERROR = "the install could not run"
APK_NOT_THE_APP = flutter_target.APK_NOT_THE_APP
APP_NOT_STARTED = flutter_device.APP_NOT_STARTED

INSTALL_BY = "api"
"""`by` of an install approval: only the local API's route asks for one."""


def replace_question(title: str) -> str:
    """ADR-021 B7, narrowed by ADR-029: asked only when the package on the device is
    another app's, which happens only between two apps built before M28 (they share
    `flutter_target.LEGACY_APPLICATION_ID`)."""
    return (
        f"This replaces {title} on this device (built before apps had their own ids). "
        "Press Install again to replace it."
    )


@dataclass(frozen=True)
class Device:
    """One device of a listing. `id` is the serial (`factory-test` for the factory's
    emulator); it reaches the desktop, never the record."""

    id: str
    kind: str
    model: str
    state: str
    factory: bool = False

    def to_json(self) -> dict[str, Any]:
        return asdict(self)


FACTORY_DEVICE = Device(
    id=FACTORY_ID, kind="emulator", model=FACTORY_ID, state="device", factory=True
)


DEVICE_KEY = "device-key"
"""A random 32-byte secret in the data folder, made 0600 on first use; never in the
record or a trace."""
KEY_BYTES = 32
_KEY_LOCK = threading.Lock()


def _device_secret(settings: Settings) -> bytes:
    path = Path(settings.data_dir) / DEVICE_KEY
    with _KEY_LOCK:
        path.parent.mkdir(parents=True, exist_ok=True)
        try:
            fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW, 0o600)
        except FileExistsError:
            fd = None
        if fd is not None:
            try:
                os.write(fd, secrets.token_bytes(KEY_BYTES))
            finally:
                os.close(fd)
        rfd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_CLOEXEC)
        try:
            data = os.read(rfd, KEY_BYTES + 1)
        finally:
            os.close(rfd)
    if len(data) != KEY_BYTES:
        raise OSError("device-key: not 32 bytes")
    return data


def device_hash(settings: Settings, identity: str) -> str:
    """What the record keeps of a device: an HMAC-SHA256 of its identity (`ro.serialno`,
    else its transport serial) with the data folder's secret, so a serial cannot be
    found again from the record."""
    return hmac.new(_device_secret(settings), identity.encode(), hashlib.sha256).hexdigest()


def identity_of(settings: Settings, device: Device, seconds: float = LIST_SECONDS) -> str:
    """The device's own serial, `adb -s <serial> shell getprop ro.serialno` (fixed argv,
    read-only): the same phone over USB, Wi-Fi and mDNS is one device. The transport
    serial when getprop fails; `factory-test` for the factory's emulator."""
    if device.factory:
        return FACTORY_ID
    adb = user_adb(settings)
    if adb is not None:
        rc, out, _ = _run(adb, ["-s", device.id, *GETPROP], min(LIST_SECONDS, seconds))
        value = out.strip()
        if rc == 0 and value and SERIAL_RE.match(value):
            return value
    return device.id


def approval_key(device_hash_: str, apk_sha256: str) -> str:
    return runner.install_key(device_hash_, apk_sha256)


# --- the user's adb ---


def user_adb(settings: Settings) -> Path | None:
    """The user's `adb`: `$ANDROID_HOME/platform-tools/adb`, else `adb` on `PATH`,
    resolved to an absolute path; None when there is none, it is not an executable regular
    file, or `path_refusal` refuses it (in a workspace, say)."""
    candidates: list[Path] = []
    home = (os.environ.get("ANDROID_HOME") or "").strip()
    if home:
        candidates.append(Path(home).expanduser() / "platform-tools" / "adb")
    on_path = shutil.which("adb")
    if on_path:
        candidates.append(Path(on_path))
    for cand in candidates:
        real = Path(os.path.realpath(cand.absolute()))
        try:
            info = real.stat()
        except OSError:
            continue
        if not stat.S_ISREG(info.st_mode) or not os.access(real, os.X_OK):
            continue
        # the file, and the folder named (a link planted in a workspace is refused too)
        if (
            flutter_env.path_refusal(real, settings) is not None
            or flutter_env.path_refusal(cand.absolute().parent, settings) is not None
        ):
            return None
        return real
    return None


def user_env() -> dict[str, str]:
    """Exactly the allow-listed environment of the user's `adb`: the real `HOME` (its
    keys and its server on 5037), a fixed `PATH` and `LANG`. No
    `ANDROID_ADB_SERVER_PORT`, so it never reaches the factory's server."""
    return {"HOME": str(Path.home()), "PATH": flutter_env.FIXED_PATH, "LANG": flutter_env.LANG}


def _run(adb: Path, args: list[str], timeout: float) -> tuple[int | None, str, str]:
    """One command of the user's `adb`, in its own group; at `timeout` the group is killed
    (rc None); with no time left nothing starts. Its server, which `adb` starts in a
    session of its own, lives on."""
    if timeout <= 0:
        return None, "", ""
    proc = subprocess.Popen(
        [str(adb), *args],
        env=user_env(),
        cwd=str(Path.home()) if Path.home().is_dir() else "/",
        stdin=subprocess.DEVNULL,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        start_new_session=True,
    )
    try:
        out, err = proc.communicate(timeout=timeout)
    except subprocess.TimeoutExpired:
        with contextlib.suppress(OSError):
            os.killpg(proc.pid, signal.SIGKILL)
        with contextlib.suppress(subprocess.TimeoutExpired, OSError, ValueError):
            proc.communicate(timeout=5)
        return None, "", ""
    text = lambda b: b[: 1 << 20].decode("utf-8", errors="replace")  # noqa: E731
    return proc.returncode, text(out), text(err)


def kind_of(serial: str) -> str:
    if _EMULATOR_RE.match(serial):
        return "emulator"
    if ":" in serial or serial.endswith(MDNS_SUFFIX):
        return "wifi"
    return "usb"


def _clean(text: str, limit: int) -> str:
    """Printable ASCII only, at most `limit` characters."""
    return "".join(c for c in text if " " <= c <= "~")[:limit].strip()


def parse_devices(text: str) -> list[Device]:
    """The devices of `adb devices -l`. A serial that fails `SERIAL_RE` or starts with `-`
    is left out, and so are `emulator-5584` (the factory's, seen by the user's server) and
    a device calling itself `factory-test`."""
    found: list[Device] = []
    for line in text.splitlines():
        parts = line.split()
        if not parts or line.startswith("List of devices") or line.startswith("*"):
            continue
        serial = parts[0]
        if not SERIAL_RE.match(serial) or serial.startswith("-"):
            continue
        if serial in (flutter_device.SERIAL, FACTORY_ID):
            continue
        state = _clean(parts[1], 20) if len(parts) > 1 else "unknown"
        model = ""
        for part in parts[2:]:
            if part.startswith("model:"):
                model = _clean(part[len("model:") :].replace("_", " "), MODEL_CHARS)
        found.append(Device(id=serial, kind=kind_of(serial), model=model, state=state))
    return found


def list_user_devices(settings: Settings, seconds: float = LIST_SECONDS) -> list[Device] | None:
    """The user's devices; None without a usable `adb`."""
    adb = user_adb(settings)
    if adb is None:
        return None
    rc, out, _ = _run(adb, ["devices", "-l"], min(LIST_SECONDS, seconds))
    return parse_devices(out) if rc == 0 else []


def connect_refusal(host: str, port: int) -> str | None:
    """`BAD_ADDRESS` unless `host` is a dotted quad in 10/8, 172.16/12 or 192.168/16 and
    `port` is 1 to 65535."""
    if not isinstance(port, int) or isinstance(port, bool) or not 1 <= port <= 65535:
        return BAD_ADDRESS
    if not isinstance(host, str) or not _DOTTED_QUAD.match(host):
        return BAD_ADDRESS
    try:
        addr = ipaddress.IPv4Address(host)
    except ValueError:
        return BAD_ADDRESS
    if not any(addr in net for net in PRIVATE_NETS):
        return BAD_ADDRESS
    return None


# --- the APK copies ---


def _digest(fd: int) -> str:
    h = hashlib.sha256()
    while chunk := os.read(fd, 1 << 20):
        h.update(chunk)
    return h.hexdigest()


def keep_apk(src: Path, artifacts: Path, arch: str) -> str | None:
    """Copy a just-built APK into the run's artifacts as `apk-<arch>.apk`, with its sha256
    beside it; the sha256, or None when `src` is not a regular file reached without a
    link. Called right after each build: the arm64 build would otherwise overwrite the
    checks' APK at `flutter_device.APK`."""
    name = APK_NAMES[arch]
    if Path(os.path.realpath(src)) != Path(os.path.abspath(src)):
        return None
    try:
        fd = os.open(src, os.O_RDONLY | os.O_NOFOLLOW | os.O_CLOEXEC)
    except OSError:
        return None
    try:
        if not stat.S_ISREG(os.fstat(fd).st_mode):
            return None
        artifacts.mkdir(parents=True, exist_ok=True)
        tmp = artifacts / f"{name}.tmp"
        tmp.unlink(missing_ok=True)
        h = hashlib.sha256()
        out = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_CLOEXEC, 0o644)
        try:
            while chunk := os.read(fd, 1 << 20):
                h.update(chunk)
                os.write(out, chunk)
        finally:
            os.close(out)
        sha = h.hexdigest()
        os.replace(tmp, artifacts / name)
        (artifacts / f"{name}{SHA_SUFFIX}").write_text(sha + "\n", encoding="utf-8")
        return sha
    finally:
        os.close(fd)


def forget_apk(artifacts: Path, arch: str) -> None:
    """Remove the kept copy and its sha256 (before a build: a failed one leaves nothing
    to install)."""
    name = APK_NAMES[arch]
    for path in (artifacts / name, artifacts / f"{name}{SHA_SUFFIX}"):
        with contextlib.suppress(FileNotFoundError):
            path.unlink()


def checks_apk_sha(values: Any) -> str | None:
    """The sha256 of the APK the latest check run built (`checks[-1].apk.sha256` in the
    record); None when the latest check run built none."""
    checks = list(values.get("checks") or [])
    if not checks:
        return None
    apk = checks[-1].get("apk") or {}
    sha = apk.get("sha256")
    return str(sha) if sha else None


def installable_shas(values: Any, artifacts: Path) -> set[str]:
    """The sha256s an emulator install may use: the latest checks' APK, and the icon
    build's (ADR-021 section 4) while it is the newest build; a later full check clears
    it from the icon entry (`icons.forget_apk`)."""
    found = {checks_apk_sha(values), icons.apk_sha(artifacts / icons.ICON_DIR)}
    return {s for s in found if s}


def kept_apk(artifacts: Path, arch: str) -> tuple[Path, str] | None:
    """The kept copy and its sha256, checked again: a regular file, no link, its bytes
    hashing to the sha256 kept with it; else None."""
    name = APK_NAMES[arch]
    path = artifacts / name
    try:
        want = (artifacts / f"{name}{SHA_SUFFIX}").read_text(encoding="utf-8").strip()
        fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_CLOEXEC)
    except OSError:
        return None
    try:
        if not stat.S_ISREG(os.fstat(fd).st_mode) or _digest(fd) != want:
            return None
    finally:
        os.close(fd)
    return path, want


def _sha_of(path: Path) -> str | None:
    try:
        fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_CLOEXEC)
    except OSError:
        return None
    try:
        return _digest(fd) if stat.S_ISREG(os.fstat(fd).st_mode) else None
    finally:
        os.close(fd)


# --- the arm64 build ---


def build_arm64(
    ws: Path,
    settings: Settings,
    artifacts: Path,
    protected: dict[str, Any],
    seconds_left: float = INSTALL_TOTAL_SECONDS,
) -> str | None:
    """A phone's APK: `build_apk` for arm64."""
    return build_apk(ws, settings, artifacts, protected, "arm64", seconds_left)


def build_apk(
    ws: Path,
    settings: Settings,
    artifacts: Path,
    protected: dict[str, Any],
    arch: ArchName,
    seconds_left: float = INSTALL_TOTAL_SECONDS,
) -> str | None:
    """`pub get --offline`, then the debug build for `arch` (`ARM64_BUILD` for a phone,
    the checks' `BUILD` for the factory's emulator), each in the ADR-019 sandbox without
    the network, with the protected check before and after and the workspace check after
    (as the checks run them); the APK kept as `apk-<arch>.apk`. Its sha256, or None.

    The copy is made while the build lock is still held: another build in the same
    workspace (the icon stage's, the checks') writes the same `app-debug.apk`."""
    from app_factory import flutter_checks  # flutter_checks imports this module lazily

    build = ARM64_BUILD if arch == "arm64" else flutter_checks.BUILD
    if arch == "x86_64":
        forget_apk(artifacts, arch)  # a failed build leaves nothing to install
    deadline = time.monotonic() + seconds_left
    for args, key in ((flutter_checks.PUB_GET_OFFLINE, "pub_get_offline"), (build, "build")):
        timeout = min(flutter_checks.TIMEOUTS[key], deadline - time.monotonic())
        if timeout <= 0:
            return None
        # one sandboxed build at a time on the machine (another run's checks may build)
        name = flutter_env.BUILD_LOCK if key == "build" else None
        with contextlib.ExitStack() as stack:
            if name is not None:
                got = stack.enter_context(flutter_env.machine_lock(settings, name, timeout))
                timeout = deadline - time.monotonic()
                if not got or timeout <= 0:
                    return None
                timeout = min(flutter_checks.TIMEOUTS[key], timeout)
            flutter_target.check_protected(ws, protected)
            try:
                res = flutter_env.execute(
                    list(args),
                    ws,
                    settings,
                    timeout=timeout,
                    scratch_root=artifacts,
                )
            finally:
                flutter_target.check_protected(ws, protected)
                outside_builder.check_workspace(ws, "after", flutter_target.TARGET)
            if res.rc != 0:
                return None
            if name is not None:  # still under the build lock
                return keep_apk(Path(os.path.realpath(ws)) / flutter_device.APK, artifacts, arch)
    return None


# --- the install (hard rule 1) ---


def _first_line(*texts: str) -> str:
    for text in texts:
        for line in text.splitlines():
            if line.strip():
                return _clean(line, LINE_CHARS)
    return ""


def install(
    record: Record,
    run_id: str,
    settings: Settings,
    device: Device,
    device_sha256: str,
    apk: Path,
    apk_sha256: str,
    seconds_left: float = INSTALL_TOTAL_SECONDS,
    *,
    package: str,
) -> str:
    """Install `apk` on `device`: "ok", `APP_NOT_STARTED` (installed, the start failed) or a
    fixed reason. First `runner.require_install_approval` (through its module): without
    an approval for this device and this APK, `NotApprovedError` and no `adb` runs. Then
    the APK's sha256 is checked again, and the package its own manifest declares must be
    `package`, the run's application id (ADR-029: the APK, not the Gradle text, decides
    which app a device updates; `APK_NOT_THE_APP` else). The factory's emulator goes
    through `flutter_device.demo_install`; a phone gets exactly `adb -s <serial> install
    -r <apk>` and the `monkey` launch."""
    runner.require_install_approval(record, run_id, device_sha256, apk_sha256)
    if _sha_of(apk) != apk_sha256:
        return APK_CHANGED
    if not flutter_target.valid_package(package) or flutter_target.apk_package(apk) != package:
        return APK_NOT_THE_APP
    deadline = time.monotonic() + seconds_left
    if seconds_left <= 0:
        return TOO_LONG
    if device.factory:
        return flutter_device.demo_install(
            settings,
            apk.parent,
            apk,
            min(flutter_device.DEMO_SECONDS, seconds_left),
            package=package,
        )
    adb = user_adb(settings)
    if adb is None:
        return NO_ADB
    rc, out, err = _run(
        adb,
        ["-s", device.id, "install", "-r", str(apk)],
        min(INSTALL_SECONDS, deadline - time.monotonic()),
    )
    if rc is None:
        return TOO_LONG
    if rc != 0 or "Success" not in out:
        both = f"{err}\n{out}".lower()
        if INCOMPATIBLE.lower() in both:
            return SIGNED_OLDER
        if "unauthorized" in both:
            return UNAUTHORIZED
        if "not found" in both or "no devices" in both:
            return NOT_FOUND
        line = _first_line(err, out)
        return f"{INSTALL_FAILED}: {line}" if line else INSTALL_FAILED
    # installed: from here on the outcome is an install, whatever the start does
    try:
        rc, _, _ = _run(
            adb,
            [
                "-s",
                device.id,
                "shell",
                "monkey",
                "-p",
                flutter_target.adb_package(package),
                "-c",
                flutter_device.LAUNCHER,
                "1",
            ],
            min(LAUNCH_SECONDS, deadline - time.monotonic()),
        )
    except (OSError, ValueError, subprocess.SubprocessError):
        rc = None
    return "ok" if rc == 0 else APP_NOT_STARTED


def _outcome_for_record(outcome: str) -> str:
    """The outcome as the record keeps it: never an `adb` line."""
    return INSTALL_FAILED if outcome.startswith(f"{INSTALL_FAILED}: ") else outcome


class DeviceService:
    """The device routes' work over a `runner.Engine` (its settings, record and state)."""

    def __init__(self, engine: Any) -> None:
        self.engine = engine
        self._listed: dict[str, Device] = {}
        self._listed_lock = threading.Lock()
        self._install_lock = threading.Lock()

    @property
    def settings(self) -> Settings:
        return cast(Settings, self.engine.settings)

    @property
    def record(self) -> Record:
        return cast(Record, self.engine.record)

    # --- GET /devices ---

    def devices(self) -> dict[str, Any]:
        """`{"devices": [...], "adb": bool}`: the factory's emulator first when the ready
        list is green, then the user's devices. This is "the last listing" an install
        must name a device from."""
        found: list[Device] = []
        if not flutter_env.ready(self.settings):
            found.append(FACTORY_DEVICE)
        users = list_user_devices(self.settings)
        found += users or []
        with self._listed_lock:
            self._listed = {d.id: d for d in found}
        return {"devices": [d.to_json() for d in found], "adb": users is not None}

    # --- POST /devices/connect ---

    def connect(self, host: str, port: int) -> dict[str, Any]:
        """`adb connect host:port` for a private IPv4 address (else `DeviceRefusedError`
        before `adb` runs); `{"ok", "reason", "devices"}` with a fresh listing."""
        refusal = connect_refusal(host, port)
        if refusal is not None:
            raise DeviceRefusedError(refusal)
        adb = user_adb(self.settings)
        if adb is None:
            raise DeviceRefusedError(NO_ADB)
        rc, out, _ = _run(adb, ["connect", f"{host}:{port}"], CONNECT_SECONDS)
        first = out.strip().lower()
        ok = rc == 0 and (first.startswith("connected to") or first.startswith("already"))
        listing = self.devices()
        return {"ok": ok, "reason": None if ok else NOT_CONNECTED, "devices": listing["devices"]}

    # --- POST /runs/{id}/install ---

    def install(
        self, run_id: str, device_id: str, replace: bool = False, by: str = INSTALL_BY
    ) -> dict[str, Any]:
        """`{"status": "installed" | "failed" | "replace", "reason", "replaces"}`. The
        refusals of T3 raise `DeviceRefusedError` before any `adb` or Flutter command."""
        if not self._install_lock.acquire(blocking=False):
            raise DeviceRefusedError(INSTALL_RUNNING)
        try:
            # the run's own lock for the whole install, as Draw a new icon takes it: the
            # two build in one workspace (`RunBusyError`, "run busy", when it is held)
            self.engine._acquire(run_id)
            try:
                return self._install(run_id, device_id, replace, by)
            finally:
                self.engine._release(run_id)
        finally:
            self._install_lock.release()

    def _install(self, run_id: str, device_id: str, replace: bool, by: str) -> dict[str, Any]:
        with self._listed_lock:
            device = self._listed.get(device_id)
        if device is None:
            raise DeviceRefusedError(NOT_LISTED)
        view = self.engine.view(run_id)  # RunNotFoundError: 404
        values: Any = self.engine.state(run_id).values
        delivered = values.get("delivered") or {}
        is_delivered = view.summary.status == "delivered" and bool(delivered.get("commit"))
        if view.waiting_for != "result" and not is_delivered:
            raise DeviceRefusedError(NOT_INSTALLABLE)
        if nodes.plan_target(values) != nodes.FLUTTER:
            raise DeviceRefusedError(NOT_PHONE_APP)
        ws = self._workspace(values, delivered if is_delivered else None)
        # M23 review fix 2: the engine's own recorded pitch commits on top are allowed
        if is_delivered and not pitch.at_delivered(
            ws, str(delivered["commit"]), self.record, self.record.app_of(run_id)
        ):
            raise DeviceRefusedError(CHANGED)
        artifacts = self.settings.artifacts_dir / run_id
        kept: tuple[Path, str] | None = None
        if device.factory:
            # the checks' copy when it matches; else (a run built before M18 kept none)
            # the x86_64 APK is built below, as a phone's arm64 one
            kept = kept_apk(artifacts, "x86_64")
            if kept is not None and kept[1] not in installable_shas(values, artifacts):
                kept = None
        elif flutter_env.read_ready(self.settings).get("arm64") is not True:
            raise DeviceRefusedError(NO_ARM64)
        deadline = time.monotonic() + INSTALL_TOTAL_SECONDS

        def left() -> float:
            return deadline - time.monotonic()

        package = nodes.application_id_of(values)
        dhash = device_hash(self.settings, identity_of(self.settings, device, left()))
        last = self._last_app_on(dhash, package)
        mine = self.record.app_of(run_id)
        if last is not None and last != mine and not replace:
            title = str((self.record.app(last) or {}).get("title") or "another app")
            return {"status": "replace", "reason": replace_question(title), "replaces": title}
        if left() <= 0:
            return {"status": "failed", "reason": TOO_LONG, "replaces": None}
        if device.factory and kept is None:
            protected = nodes.protected_of(values)
            sha = build_apk(ws, self.settings, artifacts, protected, "x86_64", left())
            if sha is None:
                reason = TOO_LONG if left() <= 0 else BUILD_FAILED
                return {"status": "failed", "reason": reason, "replaces": None}
            kept = (artifacts / APK_NAMES["x86_64"], sha)
        if not device.factory:
            listing = list_user_devices(self.settings, left()) or []
            now = {d.id: d for d in listing}.get(device.id)
            if now is None or now.state != "device":
                reason = UNAUTHORIZED if now and now.state == "unauthorized" else NOT_FOUND
                return {"status": "failed", "reason": reason, "replaces": None}
            protected = nodes.protected_of(values)
            sha = build_arm64(ws, self.settings, artifacts, protected, left())
            if sha is None:
                reason = TOO_LONG if left() <= 0 else BUILD_FAILED
                return {"status": "failed", "reason": reason, "replaces": None}
            kept = (artifacts / APK_NAMES["arm64"], sha)
            device = Device(
                id=device.id, kind=device.kind, model=now.model or device.model, state=now.state
            )
        assert kept is not None
        apk, sha = kept
        runner.record_install_approval(self.record, run_id, by, dhash, sha)
        try:
            outcome = install(
                self.record,
                run_id,
                self.settings,
                device,
                dhash,
                apk,
                sha,
                left(),
                package=package,
            )
        except (OSError, ValueError, subprocess.SubprocessError):
            # `adb` gone, a demo start that could not begin: a fixed reason, never a 500
            outcome = INSTALL_ERROR
        installed = outcome in ("ok", APP_NOT_STARTED)
        self.record.append_event(
            run_id,
            "install",
            None,
            {
                "device_kind": device.kind,
                "model": device.model,
                "apk_sha256": sha,
                "device_sha256": dhash,
                # the package the APK itself declared (`install` checked it)
                "application_id": package,
                # an install that went through counts as one, started or not (review)
                "outcome": "ok" if installed else _outcome_for_record(outcome),
                "launched": outcome == "ok",
            },
        )
        if outcome == INSTALL_ERROR:
            raise DeviceRefusedError(INSTALL_ERROR)
        return {
            "status": "installed" if installed else "failed",
            "reason": None if outcome == "ok" else outcome,
            "replaces": None,
        }

    def _workspace(self, values: dict[str, Any], delivered: dict[str, Any] | None) -> Path:
        """The run's workspace (the delivered one for a delivered run), inside the
        workspaces folder after resolving links (hard rule 2)."""
        root = Path(os.path.realpath(self.settings.workspaces_dir))
        raw = (delivered or {}).get("workspace") or values.get("workspace") or "."
        ws = Path(os.path.realpath(raw))
        if ws == root or not ws.is_relative_to(root) or not ws.is_dir():
            raise DeviceRefusedError(NOT_INSTALLABLE)
        return ws

    def _last_app_on(self, dhash: str, package: str) -> str | None:
        """B7 narrowed by ADR-029: the app of the last successful install of `package` on
        this device hash, or None. An install recorded before M28 has no
        `application_id`: it was the shared one. Apps with different ids live side by
        side, so only another app with the same id is replaced."""
        last_run: str | None = None
        for run_id, data in self.record.install_events():
            installed = data.get("application_id") or flutter_target.LEGACY_APPLICATION_ID
            if (
                data.get("device_sha256") == dhash
                and data.get("outcome") == "ok"
                and installed == package
            ):
                last_run = run_id
        if last_run is None:
            return None
        try:
            return self.record.app_of(last_run)
        except Exception:
            return None
