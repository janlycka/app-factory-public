"""M28: one Android application id per app (ADR-029, supersedes ADR-021 B7).

I1: `flutter_target.application_id` derives the id from the App Factory app id.
I2: the tests stage writes it into the app module's Gradle file (a new skeleton and every
follow-up, which moves an app built before M28 off the shared id); namespace and
`MainActivity` stay; the checks refuse a build whose workspace sets another id.
I3: every `adb` argv of the factory emulator and of an install uses the run's id.
I4: the replace question is asked only when the same package on the device is another
app's, which happens only between two apps built before M28.
"""

import dataclasses
import io
import re
import zipfile
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient

from apk_fake import axml, fake_apk
from app_factory import api, devices, flutter_device, flutter_target, graph, nodes
from app_factory.flutter_checks import LiveFlutterKit
from app_factory.plugs import ScriptedFlutterKit
from devices_fakes import SERIAL, PhoneRun, arm64_ready, phone_run, user_adb
from flutter_fakes import GOOD, make_machine
from outside_fakes import (
    PHONE_IDEA,
    oc_phone_success,
    phone_approve,
    phone_engine,
    settings_for,
    stand_in,
)

TOKEN = "t" * 40
AUTH = {"Authorization": f"Bearer {TOKEN}"}
SRC = Path(__file__).resolve().parents[1] / "src" / "app_factory"
GRADLE = "android/app/build.gradle.kts"
LEGACY = flutter_target.LEGACY_APPLICATION_ID
# Android: at least two segments, each a letter then letters, digits or underscores
VALID = re.compile(r"^[a-zA-Z][a-zA-Z0-9_]*(\.[a-zA-Z][a-zA-Z0-9_]*)+\Z")


def _gradle(application_id: str, extra: str = "") -> str:
    return (
        "android {\n"
        f'    namespace = "{flutter_target.NAMESPACE}"\n'
        "    defaultConfig {\n"
        f'        applicationId = "{application_id}"\n'
        f"{extra}"
        "    }\n"
        "}\n"
    )


# --- I1 the derivation ---


@pytest.mark.parametrize(
    ("app_id", "expected"),
    [
        ("a-20261211-e2b201", "dev.appfactory.a20261211e2b201"),
        ("20261211-e2b201", "dev.appfactory.a20261211e2b201"),
        ("App_One.Two", "dev.appfactory.apponetwo"),
        ("Žluťoučký kůň!", "dev.appfactory.luoukk"),
        ("", "dev.appfactory.a"),
        ("--..__", "dev.appfactory.a"),
        ("9", "dev.appfactory.a9"),
    ],
)
def test_i1_the_derivation(app_id: str, expected: str) -> None:
    assert flutter_target.application_id(app_id) == expected
    assert VALID.match(expected)


def test_i1_always_valid_and_at_most_100_characters() -> None:
    for app_id in ("x" * 300, "1" * 300, "a-" * 200, "ÄÖÜ" * 50, "a\n\tb\x00c", "a.b.c"):
        got = flutter_target.application_id(app_id)
        assert len(got) <= 100, app_id
        assert VALID.match(got), (app_id, got)
        assert got.startswith("dev.appfactory.")
        assert got.count(".") == 2  # the app id's own dots are removed
        assert flutter_target.application_id(app_id) == got  # deterministic


# --- I2 the skeleton, follow-ups and the guard ---


def _scripted(tmp_path: Path) -> tuple[Any, str]:
    fake = stand_in(tmp_path / "bin", [oc_phone_success(), oc_phone_success()])
    engine = phone_engine(settings_for(tmp_path, fake.program), kit=ScriptedFlutterKit())
    run_id = engine.start(PHONE_IDEA)
    view = engine.answer(run_id, "spec", phone_approve(), "t")
    assert view.waiting_for == "result", view.summary.stop_reason
    return engine, run_id


def test_i2_a_new_phone_app_gets_its_own_id_and_a_follow_up_keeps_it(tmp_path: Path) -> None:
    engine, run_id = _scripted(tmp_path)
    try:
        app_id = engine.record.app_of(run_id)
        assert app_id is not None
        own = flutter_target.application_id(app_id)
        assert own != LEGACY
        values = engine.state(run_id).values
        ws = Path(values["workspace"])
        text = (ws / GRADLE).read_text(encoding="utf-8")
        assert f'applicationId = "{own}"' in text
        assert f'namespace = "{flutter_target.NAMESPACE}"' in text  # the code layout stays
        assert flutter_target.application_id_in(ws) == own
        assert values["criteria_tests"]["application_id"] == own
        assert nodes.application_id_of(values) == own

        engine.answer(run_id, "result", {"decision": "accept"}, "t")
        follow = engine.start_follow_up(app_id, "a clear button for the log", "feature")
        pending = engine.view(follow).pending or {}
        ids = tuple(c["id"] for c in pending["spec"]["criteria"])
        view = engine.answer(follow, "spec", phone_approve(criteria_ids=ids), "t")
        assert view.waiting_for == "result", view.summary.stop_reason
        later = engine.state(follow).values
        assert later["criteria_tests"]["application_id"] == own
        assert flutter_target.application_id_in(Path(later["workspace"])) == own
    finally:
        engine.close()


def test_i2_an_app_built_before_m28_moves_to_its_own_id_on_its_follow_up(
    tmp_path: Path,
) -> None:
    """The tests stage's write: the shared id becomes the app's own; a second write
    changes nothing; a state from before M28 reads as the shared id."""
    ws = tmp_path / "ws"
    (ws / "android/app").mkdir(parents=True)
    (ws / GRADLE).write_text(_gradle(LEGACY), encoding="utf-8")
    assert nodes.application_id_of({"criteria_tests": {"protected": {}}}) == LEGACY  # type: ignore[typeddict-item]
    own = flutter_target.application_id("a-20261201-abcdef")
    assert flutter_target.set_application_id(ws, own) is True
    assert (ws / GRADLE).read_text(encoding="utf-8") == _gradle(own)
    assert flutter_target.set_application_id(ws, own) is False
    # the Groovy file of an older skeleton too
    groovy = tmp_path / "groovy"
    (groovy / "android/app").mkdir(parents=True)
    (groovy / "android/app/build.gradle").write_text(
        f'android {{\n    defaultConfig {{\n        applicationId "{LEGACY}"\n    }}\n}}\n'
    )
    assert flutter_target.set_application_id(groovy, own) is True
    assert flutter_target.application_id_in(groovy) == own


@pytest.mark.parametrize(
    "tamper",
    ["other id", "suffix", "second file", "both files", "removed", "computed"],
)
def test_i2_the_guard_refuses_another_application_id(tmp_path: Path, tamper: str) -> None:
    own = flutter_target.application_id("a-20261211-e2b201")
    ws = tmp_path / "ws"
    (ws / "android/app").mkdir(parents=True)
    (ws / GRADLE).write_text(_gradle(own), encoding="utf-8")
    assert flutter_target.check_application_id(ws, own) is None
    if tamper == "other id":
        (ws / GRADLE).write_text(_gradle("dev.appfactory.someoneelse"))
    elif tamper == "suffix":
        (ws / GRADLE).write_text(_gradle(own, '        applicationIdSuffix = ".x"\n'))
    elif tamper == "second file":
        (ws / "android/build.gradle.kts").write_text(
            'subprojects { afterEvaluate { android.defaultConfig.applicationId = "x.y" } }\n'
        )
    elif tamper == "both files":
        (ws / "android/app/build.gradle").write_text(_gradle(own))
    elif tamper == "removed":
        (ws / GRADLE).write_text(_gradle(own).replace(f'applicationId = "{own}"', ""))
    else:
        (ws / GRADLE).write_text(_gradle(own).replace(f'"{own}"', '"dev.appfactory." + "x"'))
    assert flutter_target.check_application_id(ws, own) == flutter_target.APPLICATION_ID_CHANGED


def test_i2_the_checks_refuse_the_build_with_a_fixed_reason(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    m = make_machine(tmp_path, monkeypatch, tool={"test:criteria": {"pass": "all"}})
    m.set_adb({"screens": m.screens(GOOD, GOOD)})
    own = flutter_target.application_id("a-20261211-e2b201")
    (m.ws / "android/app").mkdir(parents=True, exist_ok=True)
    (m.ws / GRADLE).write_text(_gradle(own), encoding="utf-8")
    kit = LiveFlutterKit(m.settings)
    req = dataclasses.replace(m.request(only=None), application_id=own)
    ok = kit.check(req)
    assert ok["passed"], ok
    (m.ws / GRADLE).write_text(_gradle(LEGACY), encoding="utf-8")
    out = kit.check(req)
    items = {i["name"]: i for i in out["items"]}
    assert items["flutter-build-debug"]["passed"] is False
    assert items["flutter-build-debug"]["detail"] == flutter_target.APPLICATION_ID_CHANGED
    assert items["emulator-run"]["detail"] == "skipped"
    # the icon stage's build is refused alike
    icon = kit.icon_build(req)
    assert icon["passed"] is False and icon["detail"] == flutter_target.APPLICATION_ID_CHANGED


# --- I3 every adb argv uses the run's id ---


def test_i3_no_fixed_package_in_device_code() -> None:
    for name in ("flutter_device.py", "devices.py", "flutter_checks.py", "nodes.py"):
        text = (SRC / name).read_text(encoding="utf-8")
        assert "dev.appfactory.factory_app" not in text, name
        assert not re.search(r"flutter_target\.APPLICATION_ID\b", text), name
        assert "flutter_target.NAMESPACE" not in text or name == "flutter_device.py", name
    assert not hasattr(flutter_target, "APPLICATION_ID")
    device = (SRC / "flutter_device.py").read_text(encoding="utf-8")
    # the namespace only as the activity's class, never as a package in an argv
    assert device.count("flutter_target.NAMESPACE") == 1
    assert 'ACTIVITY_CLASS = f"{flutter_target.NAMESPACE}.MainActivity"' in device


def test_i3_the_emulator_check_uninstalls_starts_and_checks_the_apps_package(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    m = make_machine(tmp_path, monkeypatch)
    m.set_adb({"screens": m.screens(GOOD, GOOD)})
    (m.ws / "build/app/outputs/flutter-apk").mkdir(parents=True, exist_ok=True)
    pkg = "dev.appfactory.a20261211e2b201"
    (m.ws / "build/app/outputs/flutter-apk/app-debug.apk").write_bytes(fake_apk(pkg))
    result = flutter_device.emulator_run(
        m.ws, m.settings, m.artifacts, m.settings.data_dir, 0, 120.0, package=pkg
    )
    assert result["passed"] is True, result
    calls = [c[2:] for c in m.adb_calls() if c[:1] == ["-s"]]
    assert ["uninstall", pkg] in calls
    assert [
        "shell",
        "am",
        "start",
        "-W",
        "-n",
        f"{pkg}/dev.appfactory.factory_app.MainActivity",
    ] in [c[:6] for c in calls]
    assert ["shell", "pidof", pkg] in calls
    assert flutter_device.activity(pkg) == f"{pkg}/dev.appfactory.factory_app.MainActivity"


def test_i3_the_demo_installs_and_starts_the_apps_package(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    m = make_machine(tmp_path, monkeypatch)
    m.set_adb({"older_key": True})
    apk = m.artifacts / "apk-x86_64.apk"
    apk.parent.mkdir(parents=True, exist_ok=True)
    pkg = "dev.appfactory.a20261211e2b201"
    apk.write_bytes(fake_apk(pkg))
    try:
        assert flutter_device.demo_install(m.settings, apk.parent, apk, package=pkg) == "ok"
    finally:
        flutter_device.recover_all(m.settings)
    calls = [c[2:] for c in m.adb_calls() if c[:1] == ["-s"]]
    assert ["uninstall", pkg] in calls
    assert ["shell", "monkey", "-p", pkg, "-c", flutter_device.LAUNCHER, "1"] in calls


# --- I4 the replace question ---


@pytest.fixture
def run(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Iterator[PhoneRun]:
    r = phone_run(tmp_path, monkeypatch)
    arm64_ready(r.m)
    yield r
    flutter_device.recover_all(r.m.settings)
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


def _installed(run: PhoneRun, device: str, application_id: str | None) -> str:
    """Another app's successful install on `device`; None as `application_id`: an event
    recorded before M28 (no id: the shared one). The other app's id."""
    other = run.engine.start(PHONE_IDEA + " Another one.")
    data: dict[str, Any] = {
        "device_kind": "usb",
        "model": "SM F731B",
        "apk_sha256": "0" * 64,
        "device_sha256": devices.device_hash(run.m.settings, device),
        "outcome": "ok",
    }
    if application_id is not None:
        data["application_id"] = application_id
    run.engine.record.append_event(other, "install", None, data)
    return str(run.engine.record.app_of(other))


def test_i4_two_m28_apps_on_one_device_need_no_question(
    run: PhoneRun, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    fake = user_adb(tmp_path, monkeypatch)
    other = flutter_target.application_id("a-other")
    _installed(run, SERIAL, other)
    body = _install(_client(run), run.run_id, SERIAL)
    assert body == {"status": "installed", "reason": None, "replaces": None}
    assert len(fake.installs()) == 2


def test_i4_an_app_built_before_m28_and_an_m28_app_coexist(
    run: PhoneRun, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    user_adb(tmp_path, monkeypatch)
    _installed(run, SERIAL, None)  # recorded before M28: the shared id
    _installed(run, SERIAL, LEGACY)  # an app built before M28, installed after
    client = _client(run)
    assert _install(client, run.run_id, SERIAL)["status"] == "installed"
    assert _install(client, run.run_id, SERIAL)["status"] == "installed"  # itself again
    own = flutter_target.application_id(str(run.engine.record.app_of(run.run_id)))
    events = [e.data for e in run.engine.record.events_after(0, run.run_id) if e.type == "install"]
    assert [e["application_id"] for e in events] == [own, own]


def test_i4_two_apps_built_before_m28_still_ask(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """This run stands for an app built before M28: its id is the shared one, so its
    checks' APK (which the emulator takes) declares that package."""
    monkeypatch.setattr(nodes, "application_id_of", lambda values: LEGACY)
    run = phone_run(tmp_path, monkeypatch)
    try:
        _two_legacy_apps(run, tmp_path, monkeypatch)
    finally:
        flutter_device.recover_all(run.m.settings)
        run.engine.close()


def _two_legacy_apps(run: PhoneRun, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    user_adb(tmp_path, monkeypatch, {"devices": []})
    other_app = _installed(run, "factory-test", None)
    title = (run.engine.record.app(other_app) or {})["title"]
    client = _client(run)
    body = _install(client, run.run_id, "factory-test")
    assert body == {
        "status": "replace",
        "reason": devices.replace_question(title),
        "replaces": title,
    }
    assert body["reason"] == (
        f"This replaces {title} on this device (built before apps had their own ids). "
        "Press Install again to replace it."
    )
    assert _install(client, run.run_id, "factory-test", replace=True)["status"] == "installed"
    # now this app is the last one with that id there: no question
    assert _install(client, run.run_id, "factory-test")["status"] == "installed"


def test_i4_a_phone_install_refuses_a_workspace_with_another_id(
    run: PhoneRun, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The APK decides, not the Gradle text: built from a workspace that names another
    app's id, it declares that package, and nothing is installed."""
    fake = user_adb(tmp_path, monkeypatch)
    gradle = run.ws / GRADLE
    gradle.write_text(_gradle("dev.appfactory.someoneelse"), encoding="utf-8")
    body = _install(_client(run), run.run_id, SERIAL)
    assert body == {
        "status": "failed",
        "reason": flutter_target.APK_NOT_THE_APP,
        "replaces": None,
    }
    assert fake.installs() == []


# --- review: the APK is the source of truth, every argv package is checked ---


def test_review_an_apk_for_another_app_is_never_installed_on_a_phone(
    run: PhoneRun, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A Gradle script that redirects only the arm64 build (the app module's line is
    right): the built APK declares another app's package; `adb install -r` would update
    that app. Refused before any `adb install`."""
    fake = user_adb(tmp_path, monkeypatch)
    real = devices.build_arm64

    def redirected(ws: Path, settings: Any, artifacts: Path, *a: Any, **kw: Any) -> str | None:
        assert real(ws, settings, artifacts, *a, **kw) is not None
        src = tmp_path / "other.apk"
        src.write_bytes(fake_apk("dev.appfactory.someoneelse", b"ARM64APK"))
        return devices.keep_apk(src, artifacts, "arm64")

    monkeypatch.setattr(devices, "build_arm64", redirected)
    assert flutter_target.check_application_id(run.ws, _own(run)) is None
    body = _install(_client(run), run.run_id, SERIAL)
    assert body["status"] == "failed"
    assert body["reason"] == flutter_target.APK_NOT_THE_APP
    assert fake.installs() == []


def test_review_the_emulator_and_the_demo_refuse_an_apk_for_another_app(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    m = make_machine(tmp_path, monkeypatch)
    m.set_adb({"screens": m.screens(GOOD, GOOD)})
    built = m.ws / "build/app/outputs/flutter-apk/app-debug.apk"
    built.parent.mkdir(parents=True, exist_ok=True)
    built.write_bytes(fake_apk("dev.appfactory.someoneelse"))
    pkg = "dev.appfactory.a20261211e2b201"
    result = flutter_device.emulator_run(
        m.ws, m.settings, m.artifacts, m.settings.data_dir, 0, 120.0, package=pkg
    )
    assert result["passed"] is False
    assert result["detail"] == flutter_target.APK_NOT_THE_APP
    calls = [c[2:] for c in m.adb_calls() if c[:1] == ["-s"]]
    assert not [c for c in calls if c[:1] in (["install"], ["uninstall"])]
    apk = m.artifacts / "apk-x86_64.apk"
    apk.write_bytes(fake_apk("dev.appfactory.someoneelse"))
    before = len(m.emulator_calls())
    assert flutter_device.demo_install(m.settings, apk.parent, apk, package=pkg) == (
        flutter_target.APK_NOT_THE_APP
    )
    assert len(m.emulator_calls()) == before  # no emulator started


def test_review_an_evaluation_uses_the_apks_own_package(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """No id given (an evaluation): the APK's declared package, never Gradle text; an APK
    that declares none falls back to the shared id."""
    m = make_machine(tmp_path, monkeypatch)
    m.set_adb({"screens": m.screens(GOOD, GOOD, GOOD, GOOD)})
    (m.ws / "android/app").mkdir(parents=True, exist_ok=True)
    (m.ws / GRADLE).write_text(_gradle("dev.appfactory.x; rm -rf /"), encoding="utf-8")
    built = m.ws / "build/app/outputs/flutter-apk/app-debug.apk"
    built.parent.mkdir(parents=True, exist_ok=True)
    for data, expected in ((fake_apk("dev.appfactory.declared"), "dev.appfactory.declared"),
                           (b"not a zip", LEGACY)):  # fmt: skip
        built.write_bytes(data)
        before = len(m.adb_calls())
        result = flutter_device.emulator_run(
            m.ws, m.settings, m.artifacts, m.settings.data_dir, 0, 120.0, package=None
        )
        assert result["passed"] is True, result
        calls = [c[2:] for c in m.adb_calls()[before:] if c[:1] == ["-s"]]
        assert ["uninstall", expected] in calls
        assert ["shell", "pidof", expected] in calls


@pytest.mark.parametrize(
    "bad",
    ["", "x", "Dev.App", "dev.app ", "dev..app", "dev.1app", "dev.app;rm", "dev.app\n",
     "dev." + "a" * 100, "-dev.app", "dev.app/.Main"],
)  # fmt: skip
def test_review_every_argv_package_is_checked(bad: str) -> None:
    assert not flutter_target.valid_package(bad)
    with pytest.raises(ValueError):
        flutter_target.adb_package(bad)
    assert flutter_target.adb_package("dev.appfactory.a_1.b2") == "dev.appfactory.a_1.b2"


def test_review_the_apk_reader(tmp_path: Path) -> None:
    """The compiled manifest's package, from the zip; anything else is None."""
    apk = tmp_path / "a.apk"
    apk.write_bytes(fake_apk("dev.appfactory.a20261211e2b201"))
    assert flutter_target.apk_package(apk) == "dev.appfactory.a20261211e2b201"
    apk.write_bytes(fake_apk("Not A Package"))
    assert flutter_target.apk_package(apk) is None
    for data in (b"", b"PK\x03\x04 broken", axml("dev.appfactory.x")):
        apk.write_bytes(data)
        assert flutter_target.apk_package(apk) is None
    no_manifest = io.BytesIO()
    with zipfile.ZipFile(no_manifest, "w") as z:
        z.writestr("classes.dex", b"x")
    apk.write_bytes(no_manifest.getvalue())
    assert flutter_target.apk_package(apk) is None
    good = axml("dev.appfactory.x")
    for cut in range(0, len(good), 7):  # truncated or garbled manifests never raise
        assert flutter_target.manifest_package(good[:cut]) in (None, "dev.appfactory.x")
        garbled = flutter_target.manifest_package(good[:cut] + b"\xff" * 9 + good[cut + 9 :])
        assert garbled is None or isinstance(garbled, str)  # `apk_package` validates it
    assert flutter_target.apk_package(tmp_path / "missing.apk") is None


def test_review_a_gradle_line_with_a_trailing_comment_is_the_apps(tmp_path: Path) -> None:
    own = flutter_target.application_id("a-20261201-abcdef")
    ws = tmp_path / "ws"
    (ws / "android/app").mkdir(parents=True)
    text = _gradle(LEGACY).replace(f'"{LEGACY}"', f'"{LEGACY}"   // TODO: your own id')
    (ws / GRADLE).write_text(text, encoding="utf-8")
    assert flutter_target.application_id_in(ws) == LEGACY
    assert flutter_target.check_application_id(ws, LEGACY) is None
    assert flutter_target.set_application_id(ws, own) is True
    assert f'applicationId = "{own}"   // TODO: your own id' in (ws / GRADLE).read_text()
    assert flutter_target.check_application_id(ws, own) is None


def test_review_an_install_whose_start_fails_is_still_recorded_as_installed(
    run: PhoneRun, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """`adb install` went through and the `monkey` start raised: the app is on the device,
    so the install counts (the replace memory follows it), with `launched` false."""
    fake = user_adb(tmp_path, monkeypatch)
    real = devices._run

    def broken_start(adb: Path, args: list[str], timeout: float) -> tuple[int | None, str, str]:
        if "monkey" in args:
            raise OSError("adb went away")
        return real(adb, args, timeout)

    monkeypatch.setattr(devices, "_run", broken_start)
    body = _install(_client(run), run.run_id, SERIAL)
    assert body == {"status": "installed", "reason": devices.APP_NOT_STARTED, "replaces": None}
    assert len(fake.installs()) == 1
    events = [e.data for e in run.engine.record.events_after(0, run.run_id) if e.type == "install"]
    assert [(e["outcome"], e["launched"], e["application_id"]) for e in events] == [
        ("ok", False, _own(run))
    ]


def _own(run: PhoneRun) -> str:
    return flutter_target.application_id(str(run.engine.record.app_of(run.run_id)))
