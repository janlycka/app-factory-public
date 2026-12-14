# ruff: noqa: E501 -- the fake script is text written into a file
"""M18 task 2 (ADR-021 section 1): a fake of the user's own `adb` and a phone run on the
stand-in machine of `flutter_fakes`.

The fake `adb` is a small Python script with `#!<sys.executable>`. Its behaviour is fixed
in the script (`PLAN`, JSON written into it); it appends what it saw (argv, the names of
its environment variables and the values of `HOME`, `PATH`, `LANG`,
`ANDROID_ADB_SERVER_PORT`) as one JSON line to its log. Nothing reaches a real device.
"""

import dataclasses
import json
import sys
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import pytest

from apk_fake import LEGACY, fake_apk
from app_factory import devices, flutter_env
from app_factory.plugs import CheckRequest, ScriptedFlutterKit
from app_factory.runner import Engine
from flutter_fakes import Machine, make_machine, read_log
from outside_fakes import PHONE_IDEA, oc_phone_success, phone_approve, phone_engine, stand_in

SERIAL = "R5CT1234ABC"
WIFI = "192.168.1.20:5555"
MDNS = "adb-R5CT1234ABC-xYz12a._adb-tls-connect._tcp"
DEVICES = [
    f"{SERIAL}            device usb:1-1 product:b0qxxx model:SM_F731B device:b0q transport_id:1",
    f"{WIFI}      device product:panther model:Pixel_7 device:panther transport_id:2",
    f"{MDNS} device product:panther model:Pixel_7a device:lynx transport_id:3",
    "emulator-5554          device product:sdk_gphone64_x86_64 model:sdk_gphone64_x86_64 device:emu64xa transport_id:4",
    "XYZ987 unauthorized usb:1-2 transport_id:5",
]

GETPROP = ["shell", "getprop", "ro.serialno"]

_ADB = r"""#!{python}
import json, os, sys
LOG = {log!r}
PLAN = json.loads({plan!r})
SAFE = ("HOME", "PATH", "LANG", "ANDROID_ADB_SERVER_PORT")
args = sys.argv[1:]
with open(LOG, "a") as f:
    f.write(json.dumps({{"argv": args, "env_names": sorted(os.environ),
                        "env": {{k: os.environ[k] for k in SAFE if k in os.environ}}}}) + "\n")
if args == ["devices", "-l"]:
    print("List of devices attached")
    for line in PLAN.get("devices", []):
        print(line)
    print()
    sys.exit(0)
if args[:1] == ["connect"]:
    print(PLAN.get("connect", "connected to " + args[1]))
    sys.exit(0)
if len(args) == 5 and args[0] == "-s" and args[2:] == ["shell", "getprop", "ro.serialno"]:
    value = PLAN.get("serialno", {{}}).get(args[1])
    if value is None:
        sys.exit(1)
    print(value)
    sys.exit(0)
if len(args) > 2 and args[0] == "-s" and args[2] == "install":
    step = PLAN.get("install", {{}})
    sys.stdout.write(step.get("out", "Performing Streamed Install\nSuccess\n"))
    sys.stderr.write(step.get("err", ""))
    sys.exit(step.get("rc", 0))
if len(args) > 3 and args[0] == "-s" and args[2:4] == ["shell", "monkey"]:
    print("Events injected: 1")
    sys.exit(PLAN.get("monkey_rc", 0))
sys.exit(0)
"""


@dataclass
class UserAdb:
    """The fake `adb` of the user's Android SDK."""

    path: Path
    log: Path

    def set(self, plan: dict[str, Any]) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.path.write_text(
            _ADB.format(python=sys.executable, log=str(self.log), plan=json.dumps(plan))
        )
        self.path.chmod(0o755)

    def entries(self) -> list[dict[str, Any]]:
        return read_log(self.log)

    def calls(self) -> list[list[str]]:
        return [e["argv"] for e in self.entries()]

    def installs(self) -> list[list[str]]:
        """Commands to a device, the read-only `getprop ro.serialno` left out."""
        return [c for c in self.calls() if c[:1] == ["-s"] and c[2:] != GETPROP]

    def getprops(self) -> list[str]:
        return [c[1] for c in self.calls() if c[:1] == ["-s"] and c[2:] == GETPROP]


def user_adb(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    plan: dict[str, Any] | None = None,
    *,
    via: str = "ANDROID_HOME",
) -> UserAdb:
    """The fake at `<tmp>/user-sdk/platform-tools/adb`, found through `ANDROID_HOME` (or,
    with `via="PATH"`, in a folder put first on `PATH` and no `ANDROID_HOME`)."""
    sdk = tmp_path / "user-sdk"
    fake = UserAdb(sdk / "platform-tools" / "adb", tmp_path / "user-adb.jsonl")
    fake.set({"devices": DEVICES} if plan is None else plan)
    if via == "ANDROID_HOME":
        monkeypatch.setenv("ANDROID_HOME", str(sdk))
    else:
        monkeypatch.delenv("ANDROID_HOME", raising=False)
        import os

        monkeypatch.setenv("PATH", f"{fake.path.parent}:{os.environ.get('PATH', '')}")
    return fake


def arm64_ready(m: Machine, value: bool = True) -> None:
    """Set `ready.json`'s `arm64` key (task 3's setup writes it)."""
    path = flutter_env.ready_path(m.settings)
    data = json.loads(path.read_text())
    data["arm64"] = value
    path.write_text(json.dumps(data))


def apk_bytes(package: str) -> bytes:
    """The checks' x86_64 APK of the app with application id `package` (M28: an install
    checks the APK's own package)."""
    return fake_apk(package, b"X86APK" * 50)


class KeepingKit(ScriptedFlutterKit):
    """The scripted kit, plus what the live kit's build does (review item 4): a full check
    keeps an APK in the run's artifacts as `apk-x86_64.apk` and puts its sha256 in the
    check result."""

    def check(self, req: CheckRequest) -> dict[str, Any]:
        result = super().check(req)
        if req.only is None:
            built = req.artifacts / "built-x86_64.apk"
            built.parent.mkdir(parents=True, exist_ok=True)
            data = apk_bytes(req.application_id or LEGACY)
            built.write_bytes(data)
            sha = devices.keep_apk(built, req.artifacts, "x86_64")
            built.unlink()
            result["apk"] = {"sha256": sha, "bytes": len(data)}
        return result


@dataclass
class PhoneRun:
    m: Machine
    engine: Engine
    run_id: str

    @property
    def ws(self) -> Path:
        return Path(self.engine.state(self.run_id).values["workspace"])

    @property
    def artifacts(self) -> Path:
        return self.m.settings.artifacts_dir / self.run_id


def phone_run(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, *, deliver: bool = False
) -> PhoneRun:
    """A phone app's run on the stand-in machine, waiting at the result approval (or,
    with `deliver`, delivered)."""
    m = make_machine(tmp_path, monkeypatch)
    fake = stand_in(tmp_path / "outside-bin", [oc_phone_success()])
    settings = dataclasses.replace(
        m.settings, opencode_bin=str(fake.program), claude_code_bin=str(fake.program)
    )
    m.settings = settings
    engine = phone_engine(settings, kit=KeepingKit())
    run_id = engine.start(PHONE_IDEA)
    view = engine.answer(run_id, "spec", phone_approve(), "t")
    assert view.waiting_for == "result", view.summary.stop_reason
    if deliver:
        view = engine.answer(run_id, "result", {"decision": "accept"}, "t")
        assert view.summary.status == "delivered", view.summary.stop_reason
    return PhoneRun(m=m, engine=engine, run_id=run_id)
