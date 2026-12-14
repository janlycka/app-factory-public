"""T4, T5, T7 (ADR-021 section 1).

T4: a phone install builds an arm64 debug APK in the ADR-019 sandbox, offline (argv with
`--target-platform` `android-arm64`, no `--share-net`), copies it to the run's artifacts
as `apk-arm64.apk`, then runs exactly `adb -s <serial> install -r <that copy>` and the
`monkey` launch. An emulator install uses the checks' APK copied as `apk-x86_64.apk`. The
checks' `flutter_device.APK` is never what gets installed.

T5: each install records an approval of kind `install` and an event `install` with the
device kind, model, the APK's sha256, the device's sha256 and the outcome. No phone serial
appears anywhere in the record.

T7 (B7, narrowed by M28 I4): when the last install of the same application id on that
device hash was a different run's app, install answers the replace question and does
nothing. With `replace: true` it installs. Only apps built before M28 share an id; the
tests give the other app's install this run's id to stand for that.
"""

import fcntl
import hashlib
import hmac
import os
import sqlite3
import stat
import threading
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient

from apk_fake import LEGACY, fake_apk
from app_factory import (
    api,
    devices,
    errors,
    flutter_checks,
    flutter_device,
    flutter_env,
    flutter_target,
    graph,
)
from app_factory.flutter_checks import LiveFlutterKit
from devices_fakes import (
    DEVICES,
    MDNS,
    SERIAL,
    WIFI,
    PhoneRun,
    apk_bytes,
    arm64_ready,
    phone_run,
    user_adb,
)
from flutter_fakes import make_machine
from outside_fakes import PHONE_IDEA

TOKEN = "t" * 40
AUTH = {"Authorization": f"Bearer {TOKEN}"}


def _package(run: PhoneRun) -> str:
    """This run's app's own application id (M28)."""
    return flutter_target.application_id(str(run.engine.record.app_of(run.run_id)))


def _x86_bytes(run: PhoneRun) -> bytes:
    """What the fake Flutter tool's x86_64 build writes in this run's workspace."""
    return fake_apk(_package(run), b"APKDATA" * 100)


def _monkey(run: PhoneRun) -> list[str]:
    """The `monkey` launch of this run's app: its own application id (M28 I3)."""
    return ["shell", "monkey", "-p", _package(run), "-c", "android.intent.category.LAUNCHER", "1"]


@pytest.fixture
def run(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Iterator[PhoneRun]:
    r = phone_run(tmp_path, monkeypatch)
    arm64_ready(r.m)
    yield r
    flutter_device.recover_all(r.m.settings)  # a demo emulator a test started
    r.engine.close()


def _client(run: PhoneRun) -> TestClient:
    e = run.engine
    client = TestClient(api.create_app(e, e.record, TOKEN, graph.graph_description()))
    assert client.get("/devices", headers=AUTH).status_code == 200
    return client


def _install(client: TestClient, run_id: str, device: str, replace: bool = False) -> Any:
    resp = client.post(
        f"/runs/{run_id}/install", headers=AUTH, json={"device": device, "replace": replace}
    )
    assert resp.status_code == 200, resp.text
    return resp.json()


def _sha(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _install_events(run: PhoneRun, run_id: str | None = None) -> list[dict[str, Any]]:
    events = run.engine.record.events_after(0, run_id or run.run_id)
    return [e.data for e in events if e.type == "install"]


def _approvals(run: PhoneRun) -> list[tuple[str, str, str]]:
    rows = run.engine.record._read(
        "SELECT kind, decision, commit_sha FROM approvals WHERE kind = 'install' ORDER BY id"
    )
    return [(r["kind"], r["decision"], r["commit_sha"]) for r in rows]


def test_t4_a_phone_gets_an_arm64_build_from_the_sandbox(
    run: PhoneRun, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    fake = user_adb(tmp_path, monkeypatch)
    client = _client(run)
    body = _install(client, run.run_id, SERIAL)
    assert body == {"status": "installed", "reason": None, "replaces": None}
    assert run.m.commands() == ["pub get --offline", "build"]
    sandboxed = [c["argv"] for c in run.m.bwrap_calls() if "--" in c["argv"]]
    assert len(sandboxed) == 2
    for argv in sandboxed:
        assert "--share-net" not in argv
    build = sandboxed[1]
    at = build.index("--target-platform")
    assert build[at + 1] == "android-arm64"
    assert build[build.index("--") :][-6:] == [
        "build",
        "apk",
        "--debug",
        "--no-pub",
        "--target-platform",
        "android-arm64",
    ]
    copy = run.artifacts / "apk-arm64.apk"
    assert copy.is_file() and not copy.is_symlink()
    assert fake.installs() == [
        ["-s", SERIAL, "install", "-r", str(copy)],
        ["-s", SERIAL, *_monkey(run)],
    ]
    assert str(run.ws / flutter_device.APK) not in str(fake.calls())


def _checks_sha(run: PhoneRun) -> str:
    checks = run.engine.state(run.run_id).values["checks"]
    return str(next(c["apk"]["sha256"] for c in reversed(checks) if c.get("apk")))


def test_t4_the_emulator_gets_the_checks_x86_64_copy(
    run: PhoneRun, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    user_adb(tmp_path, monkeypatch, {"devices": []})
    built = run.ws / flutter_device.APK
    built.parent.mkdir(parents=True, exist_ok=True)
    built.write_bytes(b"CHANGED")  # the workspace's APK is never what gets installed
    copy = run.artifacts / "apk-x86_64.apk"
    sha = _checks_sha(run)
    assert sha == _sha(copy) == hashlib.sha256(apk_bytes(_package(run))).hexdigest()
    client = _client(run)
    body = _install(client, run.run_id, "factory-test")
    assert body["status"] == "installed", body
    device = [c[2:] for c in run.m.adb_calls() if c[:2] == ["-s", "emulator-5584"]]
    assert ["install", "-r", str(copy)] in device
    assert _monkey(run) in device
    assert run.m.commands() == []  # no build for the emulator
    (event,) = _install_events(run)
    assert event["apk_sha256"] == sha
    assert event["device_kind"] == "emulator"


def _x86_sandboxed_builds(run: PhoneRun) -> list[list[str]]:
    return [
        c["argv"][c["argv"].index("--") :]
        for c in run.m.bwrap_calls()
        if "--" in c["argv"] and "build" in c["argv"][c["argv"].index("--") :]
    ]


def test_t4_no_checks_apk_builds_one_for_the_emulator(
    run: PhoneRun, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Close-out item 2: a run whose checks kept no APK (built before M18) gets the x86_64
    debug APK built on request, as a phone's arm64 one: in the sandbox, offline, kept as
    `apk-x86_64.apk` with its sha256, then installed."""
    user_adb(tmp_path, monkeypatch, {"devices": []})
    devices.forget_apk(run.artifacts, "x86_64")
    client = _client(run)
    body = _install(client, run.run_id, "factory-test")
    assert body["status"] == "installed", body
    assert run.m.commands() == ["pub get --offline", "build"]
    sandboxed = [c["argv"] for c in run.m.bwrap_calls() if "--" in c["argv"]]
    assert len(sandboxed) == 2
    for argv in sandboxed:
        assert "--share-net" not in argv
    (build,) = _x86_sandboxed_builds(run)
    assert build[-len(flutter_checks.BUILD) :] == list(flutter_checks.BUILD)
    copy = run.artifacts / "apk-x86_64.apk"
    assert copy.read_bytes() == _x86_bytes(run)
    sha = hashlib.sha256(_x86_bytes(run)).hexdigest()
    assert devices.kept_apk(run.artifacts, "x86_64") == (copy, sha)
    device = [c[2:] for c in run.m.adb_calls() if c[:2] == ["-s", "emulator-5584"]]
    assert ["install", "-r", str(copy)] in device
    (event,) = _install_events(run)
    assert (event["apk_sha256"], event["outcome"]) == (sha, "ok")


def test_t4_a_failing_emulator_build_gives_build_failed(
    run: PhoneRun, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    user_adb(tmp_path, monkeypatch, {"devices": []})
    devices.forget_apk(run.artifacts, "x86_64")
    run.m.set_tool({"build": {"rc": 1}})
    body = _install(_client(run), run.run_id, "factory-test")
    assert (body["status"], body["reason"]) == ("failed", devices.BUILD_FAILED)
    assert run.m.commands() == ["pub get --offline", "build"]
    assert devices.kept_apk(run.artifacts, "x86_64") is None
    assert run.m.emulator_calls() == []
    assert _approvals(run) == []


def test_t4_a_copy_that_changed_is_not_installed(
    run: PhoneRun, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A kept copy whose bytes or sha256 do not match the checks' is never installed: a
    fresh build replaces it (close-out item 2), and that build's copy is installed."""
    user_adb(tmp_path, monkeypatch, {"devices": []})
    client = _client(run)
    copy = run.artifacts / "apk-x86_64.apk"
    copy.write_bytes(b"SWAPPED")
    assert _install(client, run.run_id, "factory-test")["status"] == "installed"
    assert copy.read_bytes() == _x86_bytes(run)
    # a copy and side file that agree, but not with the check result in the record
    other = tmp_path / "other.apk"
    other.write_bytes(b"ANOTHER APK")
    devices.keep_apk(other, run.artifacts, "x86_64")
    assert _install(client, run.run_id, "factory-test")["status"] == "installed"
    assert copy.read_bytes() == _x86_bytes(run)
    assert run.m.commands().count("build") == 2
    shas = [e["apk_sha256"] for e in _install_events(run)]
    assert shas == [hashlib.sha256(_x86_bytes(run)).hexdigest()] * 2


def test_t4_a_failed_later_build_leaves_no_installable_copy(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Review item 4: the live checks remove the copy before each build and keep it again
    only after a build that passed; the copy's sha256 is the check result's."""
    m = make_machine(tmp_path, monkeypatch, tool={"test:criteria": {"pass": "all"}})
    result = LiveFlutterKit(m.settings).check(m.request(only=None))
    copy = m.artifacts / "apk-x86_64.apk"
    assert result["apk"]["sha256"] == _sha(copy) == _sha(m.ws / flutter_device.APK)
    assert devices.kept_apk(m.artifacts, "x86_64") == (copy, result["apk"]["sha256"])
    m.set_tool({"test:criteria": {"pass": "all"}, "build": {"rc": 1}})
    result = LiveFlutterKit(m.settings).check(m.request(only=None))
    assert "apk" not in result
    assert not copy.exists() and not (m.artifacts / "apk-x86_64.apk.sha256").exists()
    assert devices.kept_apk(m.artifacts, "x86_64") is None


def test_t4_a_copy_that_could_not_be_kept_fails_the_build(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    m = make_machine(tmp_path, monkeypatch, tool={"test:criteria": {"pass": "all"}})
    monkeypatch.setattr(devices, "keep_apk", lambda *a, **k: None)
    result = LiveFlutterKit(m.settings).check(m.request(only=None))
    build = next(i for i in result["items"] if i["name"] == "flutter-build-debug")
    assert build["passed"] is False
    assert "apk" not in result


def test_t4_install_failures_give_fixed_reasons(
    run: PhoneRun, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    fake = user_adb(tmp_path, monkeypatch)
    client = _client(run)
    fake.set(
        {
            "devices": ["R5CT1234ABC device model:SM_F731B"],
            "install": {"rc": 1, "err": "adb: failed to install x: Failure [INSTALL_FAILED_X]\n"},
        }
    )
    body = _install(client, run.run_id, SERIAL)
    assert body["status"] == "failed"
    assert body["reason"] == "install failed: adb: failed to install x: Failure [INSTALL_FAILED_X]"
    assert _install_events(run)[-1]["outcome"] == devices.INSTALL_FAILED

    fake.set({"devices": ["R5CT1234ABC unauthorized usb:1-1"]})
    assert _install(client, run.run_id, SERIAL)["reason"] == devices.UNAUTHORIZED
    fake.set({"devices": []})
    assert _install(client, run.run_id, SERIAL)["reason"] == devices.NOT_FOUND

    fake.set({"devices": ["R5CT1234ABC device model:SM_F731B"]})
    run.m.set_tool({"build": {"rc": 1}})
    body = _install(client, run.run_id, SERIAL)
    assert (body["status"], body["reason"]) == ("failed", devices.BUILD_FAILED)
    assert [c for c in fake.calls() if "install" in c][-1:] == [
        ["-s", SERIAL, "install", "-r", str(run.artifacts / "apk-arm64.apk")]
    ]  # only the first attempt reached install


def test_t5_the_approval_and_the_event_and_no_serial_in_the_record(
    run: PhoneRun, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    user_adb(tmp_path, monkeypatch)
    client = _client(run)
    assert _install(client, run.run_id, SERIAL)["status"] == "installed"
    assert _install(client, run.run_id, WIFI)["status"] == "installed"
    sha = _sha(run.artifacts / "apk-arm64.apk")
    events = _install_events(run)
    assert events == [
        {
            "device_kind": "usb",
            "model": "SM F731B",
            "apk_sha256": sha,
            "device_sha256": devices.device_hash(run.m.settings, SERIAL),
            "application_id": _package(run),  # M28: the package installed
            "outcome": "ok",
            "launched": True,
        },
        {
            "device_kind": "wifi",
            "model": "Pixel 7",
            "apk_sha256": sha,
            "device_sha256": devices.device_hash(run.m.settings, WIFI),
            "application_id": _package(run),
            "outcome": "ok",
            "launched": True,
        },
    ]
    assert _approvals(run) == [
        (
            "install",
            "approve",
            devices.approval_key(devices.device_hash(run.m.settings, SERIAL), sha),
        ),
        (
            "install",
            "approve",
            devices.approval_key(devices.device_hash(run.m.settings, WIFI), sha),
        ),
    ]
    run.engine.record.close()
    db = run.engine.record.path
    dump = "\n".join(sqlite3.connect(db).iterdump())
    raw = b"".join(p.read_bytes() for p in db.parent.glob(db.name + "*"))
    for secret in (SERIAL, WIFI, "192.168.1.20"):
        assert secret not in dump
        assert secret.encode() not in raw
        assert secret.encode().hex() not in dump.lower()


def test_t7_another_apps_install_asks_before_replacing(
    run: PhoneRun, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    fake = user_adb(tmp_path, monkeypatch)
    other = run.engine.start(PHONE_IDEA + " Another one.")
    record = run.engine.record
    assert record.app_of(other) != record.app_of(run.run_id)
    record.append_event(
        other,
        "install",
        None,
        {
            "device_kind": "usb",
            "model": "SM F731B",
            "apk_sha256": "0" * 64,
            "device_sha256": devices.device_hash(run.m.settings, SERIAL),
            "application_id": _package(run),  # M28: only a shared id is replaced
            "outcome": "ok",
        },
    )
    title = (record.app(str(record.app_of(other))) or {})["title"]
    client = _client(run)
    body = _install(client, run.run_id, SERIAL)
    assert body == {
        "status": "replace",
        "reason": devices.replace_question(title),
        "replaces": title,
    }
    assert "built before apps had their own ids" in body["reason"]
    assert fake.installs() == []
    assert run.m.commands() == []
    assert _install_events(run) == []

    body = _install(client, run.run_id, SERIAL, replace=True)
    assert body["status"] == "installed"
    assert len(fake.installs()) == 2
    # now this app is the last one there: no question
    assert _install(client, run.run_id, SERIAL)["status"] == "installed"
    # another device: no question
    assert _install(client, run.run_id, WIFI)["status"] == "installed"


def test_t7_a_failed_install_does_not_count_as_installed(
    run: PhoneRun, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    user_adb(tmp_path, monkeypatch)
    other = run.engine.start(PHONE_IDEA + " Another one.")
    run.engine.record.append_event(
        other,
        "install",
        None,
        {
            "device_kind": "usb",
            "model": "x",
            "apk_sha256": "0" * 64,
            "device_sha256": devices.device_hash(run.m.settings, SERIAL),
            "application_id": _package(run),  # M28: only a shared id is replaced
            "outcome": devices.INSTALL_FAILED,
        },
    )
    assert _install(_client(run), run.run_id, SERIAL)["status"] == "installed"


def test_t7_one_phone_over_usb_wifi_and_mdns_is_one_device(
    run: PhoneRun, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Review item 1: the device is keyed on `ro.serialno`, so the same phone over USB,
    over Wi-Fi (a new port each time) and over mDNS is one device."""
    real = "R5CTREALSERIAL"
    fake = user_adb(
        tmp_path,
        monkeypatch,
        {"devices": DEVICES, "serialno": {SERIAL: real, WIFI: real, MDNS: real}},
    )
    settings = run.m.settings
    other = run.engine.start(PHONE_IDEA + " Another one.")
    run.engine.record.append_event(
        other,
        "install",
        None,
        {
            "device_kind": "usb",
            "model": "SM F731B",
            "apk_sha256": "0" * 64,
            "device_sha256": devices.device_hash(settings, real),
            "application_id": _package(run),  # M28: only a shared id is replaced
            "outcome": "ok",
        },
    )
    client = _client(run)
    assert _install(client, run.run_id, WIFI)["status"] == "replace"
    assert _install(client, run.run_id, MDNS)["status"] == "replace"
    assert fake.installs() == []
    assert fake.getprops() == [WIFI, MDNS]
    assert _install(client, run.run_id, WIFI, replace=True)["status"] == "installed"
    assert _install(client, run.run_id, SERIAL)["status"] == "installed"  # now this app
    hashes = {e["device_sha256"] for e in _install_events(run)}
    assert hashes == {devices.device_hash(settings, real)}
    for raw in (real, SERIAL, WIFI):
        assert raw not in str(run.engine.record.events_after(0))


def test_t5_the_device_hash_is_an_hmac_with_a_secret_in_the_data_folder(
    run: PhoneRun, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Review item 1: an unsalted sha256 of a 192.168 serial is reversed in seconds."""
    settings = run.m.settings
    key = settings.data_dir / "device-key"
    assert not key.exists()
    first = devices.device_hash(settings, WIFI)
    assert key.is_file() and len(key.read_bytes()) == 32
    assert stat.S_IMODE(key.stat().st_mode) == 0o600
    assert first == hmac.new(key.read_bytes(), WIFI.encode(), hashlib.sha256).hexdigest()
    assert first != hashlib.sha256(WIFI.encode()).hexdigest()
    assert devices.device_hash(settings, WIFI) == first  # the same secret again
    user_adb(tmp_path, monkeypatch)
    assert _install(_client(run), run.run_id, SERIAL)["status"] == "installed"
    run.engine.record.close()
    db = run.engine.record.path
    raw = b"".join(p.read_bytes() for p in db.parent.glob(db.name + "*"))
    assert key.read_bytes() not in raw
    assert key.read_bytes().hex().encode() not in raw


def test_t4_setup_refresh_keeps_the_debug_keystore(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Review item 2: `fresh_home` removed `.android`, so the next build was signed with a
    new key and `install -r` failed. The debug keystore stays; the rest goes."""
    m = make_machine(tmp_path, monkeypatch)
    home = flutter_env.home_dir(m.settings)
    android = home / ".android"
    android.mkdir(parents=True, exist_ok=True)
    (android / "debug.keystore").write_bytes(b"KEYSTORE")
    (android / "debug.keystore").chmod(0o644)
    (android / "adbkey").write_text("other")
    (home / ".gradle" / "caches").mkdir(parents=True, exist_ok=True)
    flutter_env.fresh_home(m.settings)
    assert (android / "debug.keystore").read_bytes() == b"KEYSTORE"
    assert stat.S_IMODE((android / "debug.keystore").stat().st_mode) == 0o600
    assert sorted(p.name for p in android.iterdir()) == ["debug.keystore"]
    assert sorted(p.name for p in home.iterdir()) == [".android", ".pub-cache"]


def test_t4_a_keystore_that_is_a_link_is_not_kept(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    m = make_machine(tmp_path, monkeypatch)
    android = flutter_env.home_dir(m.settings) / ".android"
    android.mkdir(parents=True, exist_ok=True)
    secret = tmp_path / "secret"
    secret.write_text("not a keystore")
    (android / "debug.keystore").symlink_to(secret)
    flutter_env.fresh_home(m.settings)
    assert not os.path.lexists(android / "debug.keystore")
    assert secret.read_text() == "not a keystore"


def test_t4_an_app_signed_with_another_key_gives_its_reason(
    run: PhoneRun, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    err = (
        "adb: failed to install x.apk: Failure [INSTALL_FAILED_UPDATE_INCOMPATIBLE: "
        "Existing package dev.appfactory.factory_app signatures do not match]\n"
    )
    user_adb(tmp_path, monkeypatch, {"devices": DEVICES, "install": {"rc": 1, "err": err}})
    body = _install(_client(run), run.run_id, SERIAL)
    assert (body["status"], body["reason"]) == ("failed", devices.SIGNED_OLDER)
    assert devices.SIGNED_OLDER == (
        "signed with an older key: uninstall the factory app on the device first"
    )
    assert _install_events(run)[-1]["outcome"] == devices.SIGNED_OLDER


def test_t4_one_deadline_for_the_whole_install(
    run: PhoneRun, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Review item 3: the desktop waits 25 minutes; the engine's install (listing, build,
    install, launch) ends before that."""
    assert devices.INSTALL_TOTAL_SECONDS < 25 * 60
    user_adb(tmp_path, monkeypatch)
    client = _client(run)
    monkeypatch.setattr(devices, "INSTALL_TOTAL_SECONDS", 50.0)
    timeouts: list[float] = []
    real_execute, real_run = flutter_env.execute, devices._run

    def spy_execute(*a: Any, **kw: Any) -> Any:
        timeouts.append(kw["timeout"])
        return real_execute(*a, **kw)

    def spy_run(adb: Path, args: list[str], timeout: float) -> Any:
        timeouts.append(timeout)
        return real_run(adb, args, timeout)

    monkeypatch.setattr(flutter_env, "execute", spy_execute)
    monkeypatch.setattr(devices, "_run", spy_run)
    assert _install(client, run.run_id, SERIAL)["status"] == "installed"
    assert len(timeouts) >= 6  # getprop, listing, pub get, build, install, launch
    assert max(timeouts) <= 50.0


def test_t4_past_the_deadline_nothing_more_runs(
    run: PhoneRun, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    fake = user_adb(tmp_path, monkeypatch)
    client = _client(run)
    monkeypatch.setattr(devices, "INSTALL_TOTAL_SECONDS", 0.0)
    body = _install(client, run.run_id, SERIAL)
    assert (body["status"], body["reason"]) == ("failed", devices.TOO_LONG)
    assert fake.installs() == []
    assert run.m.commands() == []


def test_t4_concurrent_gradle_home_resets_do_not_collide(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Review item 5: two sandboxed commands at once (a phone install's build while
    another run's checks run) each reset Gradle's home; the `O_EXCL` create raised
    `FileExistsError`."""
    m = make_machine(tmp_path, monkeypatch)
    errors: list[BaseException] = []

    def reset() -> None:
        try:
            for _ in range(40):
                flutter_env.reset_gradle_home(m.settings)
        except BaseException as exc:
            errors.append(exc)

    threads = [threading.Thread(target=reset) for _ in range(8)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    assert errors == []
    props = flutter_env.home_dir(m.settings) / ".gradle" / "gradle.properties"
    assert props.read_text() == flutter_env.GRADLE_PROPERTIES


def _hold(path: Path) -> int:
    path.parent.mkdir(parents=True, exist_ok=True)
    fd = os.open(path, os.O_RDWR | os.O_CREAT)
    fcntl.flock(fd, fcntl.LOCK_EX)
    return fd


def test_t4_sandboxed_builds_take_turns(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """Review item 5: one sandboxed Flutter build at a time on the machine (a lock file in
    the data folder): the checks' build and a phone's arm64 build wait for it."""
    m = make_machine(tmp_path, monkeypatch, tool={"test:criteria": {"pass": "all"}})
    lock = m.settings.data_dir / flutter_env.BUILD_LOCK
    fd = _hold(lock)
    try:
        monkeypatch.setitem(flutter_checks.TIMEOUTS, "build", 0.5)
        result = LiveFlutterKit(m.settings).check(m.request(only=None))
        build = next(i for i in result["items"] if i["name"] == "flutter-build-debug")
        assert build["passed"] is False
        assert "build" not in m.commands()
        assert devices.build_arm64(m.ws, m.settings, m.artifacts, {}, 0.5) is None
        assert "build" not in m.commands()
    finally:
        os.close(fd)
    assert devices.build_arm64(m.ws, m.settings, m.artifacts, {}, 60.0) is not None
    assert m.commands().count("build") == 1


def test_t4_an_install_that_raises_is_recorded_and_refused(
    run: PhoneRun, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Review nit: `adb` gone, or an `OSError` in the demo start, is a 409 with a fixed
    reason and an `install` event, never a 500."""
    user_adb(tmp_path, monkeypatch, {"devices": []})
    client = _client(run)

    def broken(*_a: Any, **_k: Any) -> str:
        raise OSError("no such file: /secret/path")

    monkeypatch.setattr(flutter_device, "demo_install", broken)
    resp = client.post(f"/runs/{run.run_id}/install", headers=AUTH, json={"device": "factory-test"})
    assert resp.status_code == 409
    assert resp.json()["detail"]["error"] == devices.INSTALL_ERROR
    assert "secret" not in resp.text
    (event,) = _install_events(run)
    assert event["outcome"] == devices.INSTALL_ERROR


def test_t4_the_approval_is_by_the_api(
    run: PhoneRun, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    user_adb(tmp_path, monkeypatch)
    assert _install(_client(run), run.run_id, SERIAL)["status"] == "installed"
    rows = run.engine.record._read("SELECT \"by\" FROM approvals WHERE kind = 'install'")
    assert [r["by"] for r in rows] == [devices.INSTALL_BY] == ["api"]


@pytest.mark.parametrize(
    ("method", "path", "body"),
    [
        ("GET", "/devices", None),
        ("POST", "/devices/connect", {"host": "192.168.1.20", "port": 5555}),
        ("POST", "/runs/r-20261208-0a0b0c/install", {"device": "factory-test"}),
    ],
)
def test_t4_the_device_routes_need_the_token(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, method: str, path: str, body: Any
) -> None:
    m = make_machine(tmp_path, monkeypatch)
    fake = user_adb(tmp_path, monkeypatch)
    from app_factory.runner import Engine

    engine = Engine(m.settings)
    try:
        client = TestClient(api.create_app(engine, engine.record, TOKEN, graph.graph_description()))
        for headers in ({}, {"Authorization": "Bearer " + "x" * 40}):
            resp = client.request(method, path, headers=headers, json=body)
            assert resp.status_code == 401, (headers, resp.text)
        assert fake.calls() == []
    finally:
        engine.close()


# --- M18 close-out item 1: an install and a build in one workspace keep their own APKs ---

ARM64_BYTES = fake_apk(LEGACY, b"ARM64APK" * 100)
X86_BYTES = fake_apk(LEGACY, b"APKDATA" * 100)
"""What the fake Flutter tool's build writes for each architecture."""


@pytest.mark.parametrize("first", ["arm64", "x86_64"])
def test_t4_a_build_racing_another_build_keeps_each_architecture_s_apk(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, first: str
) -> None:
    """Close-out item 1: the phone's arm64 build and the icon stage's x86_64 build write
    the same `app-debug.apk`. Each keeps its copy and digest while it still holds the
    build lock, so the other build cannot overwrite the APK in between."""
    m = make_machine(tmp_path, monkeypatch, tool={"test:criteria": {"pass": "all"}})
    kit = LiveFlutterKit(m.settings)
    real_keep = devices.keep_apk
    others: list[threading.Thread] = []
    out: dict[str, Any] = {}

    def arm64() -> None:
        out["arm64"] = devices.build_arm64(m.ws, m.settings, m.artifacts, {}, 60.0)

    def icon() -> None:
        out["x86_64"] = kit.icon_build(m.request(only=None))

    def keep(src: Path, artifacts: Path, arch: str) -> str | None:
        if arch == first and not others:
            # the other build starts now; if this one no longer holds the build lock, it
            # runs to its end (and rewrites `app-debug.apk`) before this copy is made
            t = threading.Thread(target=icon if first == "arm64" else arm64)
            others.append(t)
            t.start()
            t.join(timeout=3.0)
        return real_keep(src, artifacts, arch)

    monkeypatch.setattr(devices, "keep_apk", keep)
    (arm64 if first == "arm64" else icon)()
    others[0].join(timeout=60.0)
    assert out["arm64"] == hashlib.sha256(ARM64_BYTES).hexdigest()
    assert out["x86_64"]["passed"] is True
    assert out["x86_64"]["apk"]["sha256"] == hashlib.sha256(X86_BYTES).hexdigest()
    assert (m.artifacts / "apk-arm64.apk").read_bytes() == ARM64_BYTES
    assert (m.artifacts / "apk-x86_64.apk").read_bytes() == X86_BYTES
    assert devices.kept_apk(m.artifacts, "arm64") is not None
    assert devices.kept_apk(m.artifacts, "x86_64") is not None


def test_t4_an_install_holds_the_run(
    run: PhoneRun, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Close-out item 1: an install holds the run's lock for its whole duration, as Draw a
    new icon does, so the two never build in one workspace at once. While the run is held,
    install answers "run busy" and nothing runs; while an install runs, the run is busy."""
    fake = user_adb(tmp_path, monkeypatch)
    client = _client(run)
    engine = run.engine
    engine._acquire(run.run_id)  # a redraw (or any other holder) has the run
    try:
        resp = client.post(f"/runs/{run.run_id}/install", headers=AUTH, json={"device": SERIAL})
    finally:
        engine._release(run.run_id)
    assert resp.status_code == 409
    assert resp.json()["detail"]["error"] == "run busy"
    assert fake.installs() == [] and run.m.commands() == []

    started, go_on = threading.Event(), threading.Event()
    real_build = devices.build_arm64
    seen: list[Any] = []

    def slow_build(*a: Any, **kw: Any) -> str | None:
        started.set()
        go_on.wait(30.0)
        return real_build(*a, **kw)

    monkeypatch.setattr(devices, "build_arm64", slow_build)
    worker = threading.Thread(target=lambda: seen.append(_install(client, run.run_id, SERIAL)))
    worker.start()
    try:
        assert started.wait(30.0)
        with pytest.raises(errors.RunBusyError):
            engine._acquire(run.run_id)  # what Draw a new icon calls first
    finally:
        go_on.set()
        worker.join(60.0)
    assert seen and seen[0]["status"] == "installed"
    engine._acquire(run.run_id)  # free again once the install ended
    engine._release(run.run_id)
