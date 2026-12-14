# ruff: noqa: E501 -- the fake scripts are text written into files
"""Fake Flutter tool, `dart`, `bwrap`, `adb` and emulator executables for M16 (ADR-019),
and a stand-in machine to run `LiveFlutterKit` on offline.

Each fake is a small Python script with `#!<sys.executable>`. Its behaviour is fixed in the
script (`PLAN`, JSON written into it), never read from the environment; it appends what it
saw (argv, cwd, pid, process group, the names of its environment variables and the values
of the fixed non-secret ones in `SAFE`) as one JSON line to its log. A test rewrites a
script to change its behaviour.

- `bwrap` reads its options as bwrap does, logs them (each bind with whether its source
  exists; each `--file` with its byte count), answers `--ro-bind / / true` with exit 0,
  and otherwise execs the command after `--` with the `--setenv` environment (from
  nothing with `--clearenv`) in the `--chdir` folder.
- `dart` (`<sdk>/bin/cache/dart-sdk/bin/dart`) is the Flutter tool when started with the
  snapshot, and `dart analyze` otherwise. Per command key (`create`, `pub get`, `pub get
  --offline`, `analyze`, `test:criteria`, `test:builder`, `build`, `config`,
  `dart-analytics`) the plan gives `rc`, `stdout`, `stderr`, `sleep`, `spawn` (a child in
  its group that sleeps), `ops` (file actions in the working folder) and the defaults
  below. `{ws}` in a text is the working folder, resolved.
- `adb` and `emulator` (in the stand-in Android SDK) play a device as their plan says.

No test runs a real Flutter command, `adb` against a device or an emulator.
"""

import dataclasses
import json
import struct
import sys
import zlib
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import pytest

from app_factory import flutter_device, flutter_env, flutter_target
from app_factory.config import Settings
from app_factory.plugs import CheckRequest

SAFE = (
    "HOME",
    "PUB_CACHE",
    "GRADLE_USER_HOME",
    "FLUTTER_ROOT",
    "ANDROID_HOME",
    "PATH",
    "LANG",
    "PUB_HOSTED_URL",
    "FLUTTER_SUPPRESS_ANALYTICS",
    "JAVA_HOME",
    "ANDROID_ADB_SERVER_PORT",
    "ADB_USB",
    "ADB_MDNS",
    "ANDROID_AVD_HOME",
    "FACTORY_EMULATOR_MARK",
)
RUN_ID = "r-20261207-0a0b0c"
FRAMEWORK = "3.50.1"
WARM_PLUGIN = ("shared_preferences_android", "2.5.5")

CRITS: list[dict[str, Any]] = [
    {"id": "c01", "says": "The counter starts at zero", "steps": [],
     "expect": [{"text": "glass-count", "contains": "Glasses: 0"}]},
    {"id": "c02", "says": "A tap adds a glass", "steps": [{"click": "add-glass"}],
     "expect": [{"text": "glass-count", "contains": "Glasses: 1"}]},
    {"id": "c03", "says": "The goal shows", "steps": [],
     "expect": [{"visible": "goal-status"}]},
]  # fmt: skip
IDS = ["c01", "c02", "c03"]

_COMMON = r"""
import json, os, signal, subprocess, sys, time
LOG = {log!r}
SAFE = {safe!r}

def log(entry):
    entry.update(argv=sys.argv[1:], cwd=os.getcwd(), pid=os.getpid(), pgid=os.getpgrp(),
                 env_names=sorted(os.environ),
                 env={{k: os.environ[k] for k in SAFE if k in os.environ}}, t=time.time())
    with open(LOG, "a") as f:
        f.write(json.dumps(entry) + "\n")
"""

_TOOL = (
    "#!{python}\n"
    + _COMMON
    + r"""
PLAN = json.loads({plan!r})
TESTS = {tests!r}

def classify(args):
    rest = [a for a in args if not a.startswith("--packages=")
            and not a.endswith("flutter_tools.snapshot") and a != "--suppress-analytics"]
    if rest[:1] == ["analyze"]:
        return "analyze", rest
    if rest[:1] == ["--disable-analytics"]:
        return "dart-analytics", rest
    if rest[:2] == ["config", "--no-analytics"]:
        return "config", rest
    if rest[:2] == ["pub", "get"]:
        return ("pub get --offline" if "--offline" in rest else "pub get"), rest
    if rest[:1] == ["create"]:
        return "create", rest
    if rest[:1] == ["test"]:
        crit = any(a.endswith("factory_criteria_test.dart") for a in rest)
        return ("test:criteria" if crit else "test:builder"), rest
    if rest[:2] == ["build", "apk"]:
        return "build", rest
    return "other", rest

def put(rel, text, binary=False):
    d = os.path.dirname(rel)
    if d:
        os.makedirs(d, exist_ok=True)
    with open(rel, "wb" if binary else "w") as f:
        f.write(text)

def ops(steps):
    for step in steps:
        op = step[0]
        if op == "write":
            put(step[1], step[2])
        elif op == "rm":
            if os.path.isdir(step[1]) and not os.path.islink(step[1]):
                import shutil
                shutil.rmtree(step[1])
            elif os.path.lexists(step[1]):
                os.unlink(step[1])
        elif op == "symlink":
            d = os.path.dirname(step[1])
            if d:
                os.makedirs(d, exist_ok=True)
            os.symlink(step[2], step[1])
        elif op == "append":
            with open(step[1], "a") as f:
                f.write(step[2])

def fill(text, ws):
    return text.replace("{{ws}}", ws)

def ev(**kw):
    print(json.dumps(kw), flush=True)

def criteria_events(ws, plan):
    path = os.path.join(ws, "test", "factory_criteria_test.dart")
    import re
    ids = re.findall(r"testWidgets\('(c\d\d)'", open(path).read()) if os.path.exists(path) else []
    red = "red-first" in ws
    passing = set(ids) if plan.get("pass") == "all" else set(plan.get("pass", []))
    ev(type="start", protocolVersion="0.1.1")
    ev(type="suite", suite={{"id": 0, "platform": "vm", "path": path}})
    ev(type="testStart", test={{"id": 1, "name": "loading " + path, "suiteID": 0}})
    if plan.get("load_error"):
        ev(type="error", testID=1, error='Failed to load "' + path + '": Compilation failed', isFailure=False)
        ev(type="testDone", testID=1, result="error", skipped=False, hidden=False)
        return
    ev(type="testDone", testID=1, result="success", skipped=False, hidden=True)
    n = 2
    for cid in ids:
        if cid in plan.get("drop", []):
            continue
        copies = 2 if cid in plan.get("dupe", []) else 1
        for _ in range(copies):
            ev(type="testStart", test={{"id": n, "name": cid, "suiteID": 0}})
            if cid in plan.get("skip", []):
                ev(type="testDone", testID=n, result="success", skipped=True, hidden=False)
            elif cid in plan.get("hidden", []):
                ev(type="testDone", testID=n, result="success", skipped=False, hidden=True)
            elif not red and cid in passing:
                ev(type="testDone", testID=n, result="success", skipped=False, hidden=False)
            elif cid in plan.get("failure", []):
                ev(type="error", testID=n, error="Expected: one\n  Actual: none\nline three\nline four", isFailure=True)
                ev(type="testDone", testID=n, result="failure", skipped=False, hidden=False)
            else:
                ev(type="print", testID=n, message=plan.get("marker", "EXCEPTION CAUGHT BY FLUTTER TEST FRAMEWORK"))
                ev(type="error", testID=n, error="Test failed. See exception logs above.\nsecond\nthird\nfourth", isFailure=False)
                ev(type="testDone", testID=n, result="error", skipped=False, hidden=False)
            n += 1
    other = os.path.join(ws, "test", "other_test.dart")
    for cid in plan.get("other_suite", []):
        ev(type="suite", suite={{"id": 50, "platform": "vm", "path": other}})
        ev(type="testStart", test={{"id": 51, "name": cid, "suiteID": 50}})
        ev(type="testDone", testID=51, result="success", skipped=False, hidden=False)
    ev(type="done", success=False)

def builder_events(ws, files, plan):
    results = plan.get("results", {{}})
    n = 100
    for i, rel in enumerate(files):
        path = os.path.join(ws, rel)
        ev(type="suite", suite={{"id": i, "platform": "vm", "path": path}})
        ev(type="testStart", test={{"id": n, "name": "loading " + path, "suiteID": i}})
        if rel in plan.get("load_error", []):
            ev(type="testDone", testID=n, result="error", skipped=False, hidden=False)
            n += 1
            continue
        ev(type="testDone", testID=n, result="success", skipped=False, hidden=True)
        n += 1
        for res in results.get(rel, ["success"]):
            ev(type="testStart", test={{"id": n, "name": rel + " test " + str(n), "suiteID": i}})
            if res != "success":
                ev(type="error", testID=n, error="builder test broke\nat line 2", isFailure=res == "failure")
            ev(type="testDone", testID=n, result=res, skipped=False, hidden=False)
            n += 1

SKELETON = {{
    "pubspec.yaml": "name: factory_app\ndescription: x\npublish_to: none\nversion: 1.0.0+1\nenvironment:\n  sdk: ^3.10.0\ndependencies:\n  flutter:\n    sdk: flutter\n  material_ui: ^1.1.0\ndev_dependencies:\n  flutter_test:\n    sdk: flutter\n  flutter_lints: ^6.0.0\n",
    "pubspec.lock": '{{"packages": {{"material_ui": {{"dependency": "direct main", "description": {{"name": "material_ui", "sha256": "ab", "url": "https://pub.dev"}}, "source": "hosted", "version": "1.12.0"}}}}, "sdks": {{"dart": ">=3.10.0"}}}}\n',
    "lib/main.dart": "import 'package:material_ui/material_ui.dart';\nvoid main() {{}}\n",
    "analysis_options.yaml": "include: package:flutter_lints/flutter.yaml\n",
    ".gitignore": ".dart_tool/\nbuild/\n",
    ".metadata": "version: 3.50.1\n",
    "README.md": "# factory_app\n",
    ".idea/workspace.xml": "<x/>\n",
    ".idea/libraries/Dart_SDK.xml": "<x/>\n",
    "factory_app.iml": "<x/>\n",
    "android/factory_app_android.iml": "<x/>\n",
    "android/app/build.gradle.kts": 'android {{\n    namespace = "dev.appfactory.factory_app"\n    defaultConfig {{\n        applicationId = "dev.appfactory.factory_app"\n    }}\n}}\n',
    "android/.gitignore": ".gradle/\n",
    "android/gradlew": "#!/bin/sh\n",
}}

def nth(key):
    # how many times `key` ran before (a count file beside the log)
    path = os.path.join(os.path.dirname(LOG), "count-" + key.replace(" ", "_"))
    n = int(open(path).read()) if os.path.exists(path) else 0
    with open(path, "w") as f:
        f.write(str(n + 1))
    return n

def main():
    key, rest = classify(sys.argv[1:])
    plan = dict(PLAN.get(key, {{}}))
    if nth(key) == 0 and "first" in plan:  # the first run of `key` only
        plan.update(plan["first"])
    ws = os.path.realpath(os.getcwd())
    entry = {{"key": key}}
    if plan.get("spawn"):
        child = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(600)"])
        entry["child"] = child.pid
    if plan.get("look"):
        entry["look"] = {{p: os.path.lexists(p) for p in plan["look"]}}
        if os.path.exists("test/factory_criteria_test.dart"):
            entry["criteria_file"] = open("test/factory_criteria_test.dart").read()
    log(entry)
    if key == "create":
        for rel, text in SKELETON.items():
            put(rel, text)
    elif key in ("pub get", "pub get --offline"):
        put(".dart_tool/package_config.json", '{{"configVersion": 2, "packages": []}}')
        plugins = plan.get("plugins", PLAN.get("plugins", []))
        put(".flutter-plugins-dependencies", json.dumps({{"plugins": {{"android": plugins}}}}))
    elif key == "build" and plan.get("apk", "file") == "file":
        # each architecture its own bytes (M18 close-out: two builds in one workspace)
        arm = any(a.endswith("android-arm64") for a in rest)
        # an APK whose manifest names the Gradle file's applicationId, as a real build's
        sys.path.insert(0, TESTS)
        from apk_fake import fake_apk, gradle_package
        gradle = "android/app/build.gradle.kts"
        text = open(gradle).read() if os.path.isfile(gradle) else None
        marker = (b"ARM64APK" if arm else b"APKDATA") * 100
        put("build/app/outputs/flutter-apk/app-debug.apk", fake_apk(gradle_package(text), marker), binary=True)
    elif key == "build" and plan.get("apk") == "link":
        os.makedirs("build/app/outputs/flutter-apk", exist_ok=True)
        with open(plan["outside"], "wb") as f:
            f.write(b"APK")
        os.symlink(plan["outside"], "build/app/outputs/flutter-apk/app-debug.apk")
    ops(plan.get("ops", []))
    if key == "test:criteria" and "stdout" not in plan:
        for line in plan.get("raw_lines", []):
            print(line, flush=True)
        criteria_events(ws, plan)
    elif key == "test:builder" and "stdout" not in plan:
        files = [a for a in rest[1:] if not a.startswith("--")]
        builder_events(ws, files, plan)
    if "stdout" in plan:
        sys.stdout.write(fill(plan["stdout"], ws))
        sys.stdout.flush()
    if "stderr" in plan:
        sys.stderr.write(fill(plan["stderr"], ws))
    if plan.get("sleep"):
        time.sleep(plan["sleep"])
    return plan.get("rc", 0)

sys.exit(main())
"""
)

_BWRAP = (
    "#!{python}\n"
    + _COMMON
    + r"""
ARITY = {{"--tmpfs": 1, "--proc": 1, "--dev": 1, "--chdir": 1, "--ro-bind": 2, "--bind": 2,
         "--symlink": 2, "--setenv": 2, "--file": 2}}
args = sys.argv[1:]
i = 0
env = {{}}
clear = False
chdir = None
binds = []
files = []
while i < len(args) and args[i] != "--":
    a = args[i]
    if a in ARITY:
        vals = args[i + 1:i + 1 + ARITY[a]]
        if a == "--setenv":
            env[vals[0]] = vals[1]
        elif a == "--chdir":
            chdir = vals[0]
        elif a in ("--bind", "--ro-bind"):
            binds.append([a, vals[0], vals[1], os.path.exists(vals[0])])
        elif a == "--file":
            data = b""
            while True:
                chunk = os.read(int(vals[0]), 65536)
                if not chunk:
                    break
                data += chunk
            files.append([vals[1], len(data)])
        i += 1 + ARITY[a]
    elif a.startswith("--"):
        if a == "--clearenv":
            clear = True
        i += 1
    else:
        break
cmd = args[i + 1:] if i < len(args) and args[i] == "--" else args[i:]
log({{"binds": binds, "files": files}})
if cmd == ["true"]:
    sys.exit(0)
new_env = dict(env) if clear else dict(os.environ, **env)
if chdir:
    os.chdir(chdir)
os.execve(cmd[0], cmd, new_env)
"""
)

_ADB = (
    "#!{python}\n"
    + _COMMON
    + r"""
PLAN = json.loads({plan!r})
STATE = {state!r}

def count(name):
    path = os.path.join(STATE, name)
    n = int(open(path).read()) if os.path.exists(path) else 0
    with open(path, "w") as f:
        f.write(str(n + 1))
    return n

def main():
    args = sys.argv[1:]
    log({{}})
    if args == ["devices"]:
        print("List of devices attached")
        for s in PLAN.get("devices", []):
            print(s + "\tdevice")
        return 0
    if args == ["kill-server"]:
        return 0
    if len(args) < 3 or args[0] != "-s":
        return 1
    serial, rest = args[1], args[2:]
    props = dict(PLAN.get("props", {{"ro.kernel.qemu": "1", "ro.boot.qemu": "1"}}))
    if rest == ["wait-for-device"]:
        return 0
    if rest[:2] == ["shell", "getprop"]:
        name = rest[2]
        if name == "sys.boot_completed":
            n = count("boot")
            print("1" if n >= PLAN.get("boot_after", 0) else "")
            return 0
        print(props.get(name, ""))
        return 0
    if rest == ["emu", "avd", "name"]:
        print(PLAN.get("avd_name", "factory-test"))
        print("OK")
        return 0
    if rest == ["emu", "kill"]:
        if PLAN.get("emu_kill") == "die":
            info = json.load(open(os.path.join(STATE, "emulator.json")))
            os.kill(info["pid"], signal.SIGKILL)
        return 0
    if rest[:1] == ["install"]:
        if PLAN.get("older_key") and not os.path.exists(os.path.join(STATE, "uninstalled")):
            # As the real adb: the reason goes to stderr, only the banner to stdout.
            print("Performing Streamed Install")
            print("adb: failed to install x.apk: Failure [INSTALL_FAILED_UPDATE_INCOMPATIBLE: "
                  "Existing package signatures do not match newer version; ignoring!]",
                  file=sys.stderr)
            return 1
        return PLAN.get("install_rc", 0)
    if rest[:1] == ["uninstall"]:
        if PLAN.get("older_key"):
            if PLAN.get("uninstall_rc", 0) != 0:
                return PLAN["uninstall_rc"]
            open(os.path.join(STATE, "uninstalled"), "w").close()
            return 0
        return 1
    if rest[:3] == ["shell", "am", "start"]:
        print(PLAN.get("am_start", "Starting: Intent\nStatus: ok\nLaunchState: COLD\nTotalTime: 900"))
        return 0
    if rest[:2] == ["shell", "pidof"]:
        if PLAN.get("pidof", "4242"):
            print(PLAN.get("pidof", "4242"))
            return 0
        return 1
    if rest == ["exec-out", "screencap", "-p"]:
        screens = PLAN.get("screens", [])
        if not screens:
            return 1
        n = count("screens")
        with open(screens[min(n, len(screens) - 1)], "rb") as f:
            sys.stdout.buffer.write(f.read())
        return 0
    if rest[:5] == ["shell", "cmd", "connectivity", "airplane-mode", "enable"]:
        return PLAN.get("airplane_rc", 0)
    if rest == ["shell", "settings", "get", "global", "airplane_mode_on"]:
        print(PLAN.get("airplane_on", "1"))
        return 0
    if rest[:5] == ["shell", "cmd", "connectivity", "airplane-mode", "disable"]:
        return PLAN.get("airplane_off_rc", 0)
    if rest[:2] == ["shell", "cmd"]:
        return 0
    return 0

sys.exit(main())
"""
)

_EMULATOR = (
    "#!{python}\n"
    + _COMMON
    + r"""
STATE = {state!r}
PROGRESS = {progress!r}
CHILD = "import os, time\nos.setsid()\ntime.sleep(600)\n"
progress = json.load(open(PROGRESS)) if os.path.exists(PROGRESS) else None
child = subprocess.Popen([sys.executable, "-c", CHILD])
log({{"child": child.pid, "progress": progress}})
with open(os.path.join(STATE, "emulator.json"), "w") as f:
    json.dump({{"pid": os.getpid(), "pgid": os.getpgrp(), "child": child.pid}}, f)
time.sleep(600)
"""
)


def _write(path: Path, text: str) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")
    path.chmod(0o755)
    return path


def read_log(path: Path) -> list[dict[str, Any]]:
    if not path.exists():
        return []
    return [json.loads(line) for line in path.read_text().splitlines() if line.strip()]


# --- images ---

PNG_SIGNATURE = b"\x89PNG\r\n\x1a\n"


def png(width: int, height: int, pixel: Any) -> bytes:
    """An 8-bit RGBA PNG; `pixel(x, y)` gives an `(r, g, b, a)` tuple."""
    rows = b"".join(
        b"\x00" + b"".join(bytes(pixel(x, y)) for x in range(width)) for y in range(height)
    )

    def chunk(kind: bytes, data: bytes) -> bytes:
        body = kind + data
        return struct.pack(">I", len(data)) + body + struct.pack(">I", zlib.crc32(body))

    header = struct.pack(">IIBBBBB", width, height, 8, 6, 0, 0, 0)
    return (
        PNG_SIGNATURE
        + chunk(b"IHDR", header)
        + chunk(b"IDAT", zlib.compress(rows))
        + chunk(b"IEND", b"")
    )


FLAT = png(8, 8, lambda x, y: (255, 255, 255, 255))
PALE = png(8, 8, lambda x, y: (250, 250, 250, 255) if x < 4 else (240, 240, 240, 255))
GOOD = png(8, 8, lambda x, y: (0, 0, 0, 255) if (x + y) % 2 else (200, 30, 30, 255))
OTHER = png(8, 8, lambda x, y: (0, 0, 200, 255) if x == y else (10, 200, 30, 255))


# --- the stand-in machine ---


@dataclass
class Machine:
    """A stand-in machine under `tmp`: the factory's Flutter folder with a stand-in SDK
    copy, an Android SDK with fake `adb` and `emulator`, an AVD, a fake `bwrap` first on
    `PATH`, a stand-in `/dev/kvm`, and a phone app's workspace with its criteria file and
    protected files."""

    tmp: Path
    settings: Settings
    logs: Path
    state: Path
    protected: dict[str, Any]

    @property
    def fh(self) -> Path:
        return Path(self.settings.flutter_home)

    @property
    def sdk(self) -> Path:
        return self.fh / "sdk"

    @property
    def android(self) -> Path:
        return Path(str(self.settings.android_home))

    @property
    def ws(self) -> Path:
        return self.settings.workspaces_dir / RUN_ID

    @property
    def artifacts(self) -> Path:
        return self.settings.artifacts_dir / RUN_ID

    @property
    def tool_log(self) -> Path:
        return self.logs / "tool.jsonl"

    def tool_calls(self) -> list[dict[str, Any]]:
        return read_log(self.tool_log)

    def commands(self) -> list[str]:
        return [c["key"] for c in self.tool_calls()]

    def bwrap_calls(self) -> list[dict[str, Any]]:
        return read_log(self.logs / "bwrap.jsonl")

    def adb_calls(self) -> list[list[str]]:
        return [c["argv"] for c in read_log(self.logs / "adb.jsonl")]

    def adb_entries(self) -> list[dict[str, Any]]:
        return read_log(self.logs / "adb.jsonl")

    def emulator_calls(self) -> list[dict[str, Any]]:
        return read_log(self.logs / "emulator.jsonl")

    def emulator_state(self) -> dict[str, Any]:
        path = self.state / "emulator.json"
        return json.loads(path.read_text()) if path.exists() else {}

    def set_tool(self, plan: dict[str, Any], python: str | None = None) -> None:
        text = _TOOL.format(
            python=python or sys.executable,
            log=str(self.tool_log),
            safe=SAFE,
            plan=json.dumps(plan),
            tests=str(Path(__file__).resolve().parent),
        )
        _write(self.sdk / flutter_env.DART, text)

    def set_adb(self, plan: dict[str, Any]) -> None:
        text = _ADB.format(
            python=sys.executable,
            log=str(self.logs / "adb.jsonl"),
            safe=SAFE,
            plan=json.dumps(plan),
            state=str(self.state),
        )
        _write(self.android / "platform-tools" / "adb", text)

    def screens(self, *images: bytes) -> list[str]:
        """Write `images` as files for the fake `adb`'s `screens` plan."""
        out = []
        start = len(list(self.state.glob("screen-*")))
        for n, data in enumerate(images):
            path = self.state / f"screen-{start + n}.png"
            path.write_bytes(data)
            out.append(str(path))
        return out

    def request(
        self,
        only: str | None = "criteria",
        seconds_left: float = 600.0,
        criteria: list[dict[str, Any]] | None = None,
        round: int = 0,
    ) -> CheckRequest:
        self.artifacts.mkdir(parents=True, exist_ok=True)
        return CheckRequest(
            run_id=RUN_ID,
            workspace=self.ws,
            round=round,
            artifacts=self.artifacts,
            data_dir=self.settings.data_dir,
            only=only,
            criteria=CRITS if criteria is None else criteria,
            target=flutter_target.TARGET,
            protected=self.protected,
            seconds_left=seconds_left,
        )


WS_FILES = {
    "pubspec.yaml": (
        "name: factory_app\ndescription: An app.\npublish_to: none\nversion: 1.0.0+1\n"
        "environment:\n  sdk: ^3.10.0\ndependencies:\n  flutter:\n    sdk: flutter\n"
        "  material_ui: ^1.1.0\n  shared_preferences: ^2.5.0\n"
        "dev_dependencies:\n  flutter_test:\n    sdk: flutter\n"
    ),
    "pubspec.lock": (
        'packages:\n  material_ui:\n    dependency: "direct main"\n    description:\n'
        '      name: material_ui\n      sha256: ab\n      url: "https://pub.dev"\n'
        '    source: hosted\n    version: "1.12.0"\n  flutter:\n    dependency: "direct main"\n'
        '    description: flutter\n    source: sdk\n    version: "0.0.0"\n'
        'sdks:\n  dart: ">=3.10.0 <4.0.0"\n'
    ),
    "lib/main.dart": flutter_target.MAIN_DART,
    "analysis_options.yaml": "include: package:flutter_lints/flutter.yaml\n",
    ".gitignore": ".dart_tool/\nbuild/\n",
}


def make_sdk(sdk: Path, pub: Path) -> None:
    """A stand-in SDK copy: the version file, `bin/cache` with folders, the snapshot and
    small files, the tool's package config naming `pub`, and the Gradle plugin."""
    cache = sdk / "bin" / "cache"
    for d in ("artifacts", "dart-sdk/bin", "downloads", "pkg", "flutter_web_sdk"):
        (cache / d).mkdir(parents=True, exist_ok=True)
    (cache / "flutter.version.json").write_text(json.dumps({"frameworkVersion": FRAMEWORK}))
    (cache / "flutter_tools.snapshot").write_bytes(b"SNAPSHOT")
    for name in ("lockfile", "engine.stamp", "engine.realm", "libimobiledevice.stamp"):
        (cache / name).write_text(f"{name}\n")
    (cache / "artifacts" / "engine.bin").write_bytes(b"ENGINE")
    tools = sdk / "packages" / "flutter_tools"
    (tools / ".dart_tool").mkdir(parents=True, exist_ok=True)
    (tools / ".dart_tool" / "package_config.json").write_text(
        json.dumps(
            {
                "configVersion": 2,
                "packages": [
                    {"name": "args", "rootUri": f"file://{pub}/hosted/pub.dev/args-2.5.0"},
                    {"name": "flutter_tools", "rootUri": "../"},
                ],
            }
        )
    )
    (tools / "gradle" / "src").mkdir(parents=True, exist_ok=True)
    (tools / "gradle" / "src" / "Plugin.kt").write_text("// plugin\n")
    (sdk / "bin" / "flutter").write_text("#!/bin/sh\n")


def make_machine(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    *,
    tool: dict[str, Any] | None = None,
    adb: dict[str, Any] | None = None,
    root: Path | None = None,
    python: str | None = None,
    **settings_kw: Any,
) -> Machine:
    """The stand-in machine (see `Machine`); `root` (default `tmp_path`) holds it all."""
    base = root or tmp_path
    logs = base / "logs"
    state = base / "state"
    logs.mkdir(parents=True, exist_ok=True)
    state.mkdir(parents=True, exist_ok=True)
    android = base / "android"
    settings = Settings.for_data_dir(base / "data", env_file=base / ".env")
    settings = dataclasses.replace(settings, android_home=str(android), **settings_kw)
    fh = Path(settings.flutter_home)
    pub = fh / "home" / ".pub-cache"
    plugin = pub / "hosted" / "pub.dev" / f"{WARM_PLUGIN[0]}-{WARM_PLUGIN[1]}"
    (plugin / "android").mkdir(parents=True, exist_ok=True)
    (plugin / "android" / "build.gradle").write_text("// plugin\n")
    (pub / "hosted" / "pub.dev" / "args-2.5.0").mkdir(parents=True, exist_ok=True)
    (fh / "adb-home").mkdir(parents=True, exist_ok=True)
    make_sdk(fh / "sdk", pub)
    (fh / "ready.json").write_text(
        json.dumps(
            {
                "frameworkVersion": FRAMEWORK,
                "date": "2026-12-07",
                "packages": ["material_ui", "shared_preferences", "path_provider"],
                "android_plugins": [{"name": WARM_PLUGIN[0], "version": WARM_PLUGIN[1]}],
            }
        )
    )
    bindir = base / "bin"
    _write(
        bindir / "bwrap",
        _BWRAP.format(python=sys.executable, log=str(logs / "bwrap.jsonl"), safe=SAFE),
    )
    _write(
        android / "emulator" / "emulator",
        _EMULATOR.format(
            python=sys.executable,
            log=str(logs / "emulator.jsonl"),
            safe=SAFE,
            state=str(state),
            progress=str(settings.artifacts_dir / RUN_ID / "emulator-current.json"),
        ),
    )
    avd = base / "avd"
    avd.mkdir(parents=True, exist_ok=True)
    (avd / "factory-test.ini").write_text("path=x\n")
    kvm = base / "kvm"
    kvm.write_text("")
    monkeypatch.setenv("PATH", f"{bindir}:/usr/bin:/bin")
    monkeypatch.setenv("ANDROID_AVD_HOME", str(avd))
    monkeypatch.setattr(flutter_env, "KVM", kvm)
    # the fake device answers at once: shorter pauses keep a full run under a few seconds
    monkeypatch.setattr(flutter_device, "KILL_WAIT", 0.5)
    monkeypatch.setattr(flutter_device, "SHOT_PAUSE", 0.05)
    monkeypatch.setattr(flutter_device, "BOOT_POLL", 0.05)
    m = Machine(tmp=base, settings=settings, logs=logs, state=state, protected={})
    m.set_tool(tool or {}, python=python)
    m.set_adb(adb if adb is not None else {"screens": m.screens(GOOD, GOOD)})
    ws = m.ws
    ws.mkdir(parents=True, exist_ok=True)
    for rel, text in WS_FILES.items():
        flutter_target.write_file(ws, rel, text)
    m.protected = flutter_target.protect(ws, flutter_target.generate(CRITS))
    return m


def analyze_line(severity: str, code: str, rel: str, line: int, message: str) -> str:
    """One line of `dart analyze --format=machine` with `{ws}` for the workspace."""
    return f"{severity}|STATIC_WARNING|{code}|{{ws}}/{rel}|{line}|3|4|{message}\n"


def item(result: dict[str, Any], name: str) -> dict[str, Any]:
    return next(i for i in result["items"] if i["name"] == name)
